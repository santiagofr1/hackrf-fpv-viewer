"""Grabacion de lo que se ve a mp4, mandando cuadros RGB crudos a ffmpeg por una tuberia.
Los cuadros se graban como llegan del motor (campo, bob o cuadro) y se escalan a 640x480; con
el audio prendido se guarda el PCM aparte y al cerrar se agrega como pista AAC.

El hilo del motor solo encola referencias; un hilo propio reescala, ajusta el tiempo y
escribe. Si ffmpeg no da abasto la cola se llena y se descartan cuadros, nunca se atrasa la UI.
"""
import queue
import shutil
import subprocess
import threading
import time
from pathlib import Path

from PIL import Image

ANCHO, ALTO = 640, 480              # salida 4:3, como se ve en pantalla
CUADROS_POR_S = {"PAL": 50.0, "NTSC": 60000 / 1001}
COLA = 12
FALTA_FFMPEG = "Falta ffmpeg: sudo apt install ffmpeg"


def hay_ffmpeg():
    return shutil.which("ffmpeg") is not None


def carpeta_por_defecto():
    return Path(__file__).resolve().parent.parent.parent / "grabaciones"


def nombre(carpeta, sufijo):
    """Ruta con fecha y hora: grabaciones/fpv_20261208_153012.mp4"""
    carpeta = Path(carpeta)
    carpeta.mkdir(parents=True, exist_ok=True)
    return carpeta / (time.strftime("fpv_%Y%m%d_%H%M%S") + sufijo)


class GrabadorVideo:
    def __init__(self, carpeta, crf=20):
        self.carpeta, self.crf = Path(carpeta), crf
        self.ruta = None
        self.error = ""
        self.descartados = 0
        self.escritos = 0
        self._cola = None
        self._hilo = None
        self._inicio = 0.0
        self._fin = None
        self._pcm = None            # archivo temporal con el audio crudo
        self._pcm_ruta = None
        self._t_audio = None        # cuando llego el primer trozo de audio
        self._t_video = None        # cuando llego el primer cuadro
        self.audio_bytes = 0
        self.audio_senal = False    # hubo subportadora en algun momento
        self.audio_error = ""

    @property
    def activo(self):
        return self._cola is not None and self._fin is None

    @property
    def terminado(self):
        return self._hilo is not None and not self._hilo.is_alive()

    @property
    def segundos(self):
        return (self._fin or time.monotonic()) - self._inicio if self._cola else 0.0

    def iniciar(self, norma, con_audio=False):
        """Arranca ffmpeg. Devuelve la ruta; levanta OSError con el motivo si no puede.
        con_audio: guarda tambien el audio que llegue por agregar_audio."""
        if not hay_ffmpeg():
            raise OSError(FALTA_FFMPEG)
        fps = CUADROS_POR_S.get(norma, 50.0)
        self.ruta = nombre(self.carpeta, ".mp4")
        self.error = ""
        self.descartados = self.escritos = 0
        self.audio_bytes, self.audio_senal, self.audio_error = 0, False, ""
        self._t_audio = self._t_video = None
        self._pcm_ruta = self.ruta.with_suffix(".pcm") if con_audio else None
        self._pcm = open(self._pcm_ruta, "wb") if con_audio else None
        orden = ["ffmpeg", "-y", "-loglevel", "error",
                 "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{ANCHO}x{ALTO}",
                 "-framerate", f"{fps:.5f}", "-i", "-",
                 "-c:v", "libx264", "-preset", "veryfast", "-crf", str(self.crf),
                 "-pix_fmt", "yuv420p", str(self.ruta)]
        proc = subprocess.Popen(orden, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                stderr=subprocess.PIPE)
        self._cola = queue.Queue(COLA)
        self._fin = None
        self._inicio = time.monotonic()
        self._hilo = threading.Thread(target=self._escribir, args=(proc, fps), daemon=True)
        self._hilo.start()
        return self.ruta

    def agregar(self, cuadro):
        """cuadro = (norma, ancho, alto, rgb), tal como llega del motor. Nunca bloquea."""
        if not self.activo:
            return
        try:
            self._cola.put_nowait((time.monotonic(), cuadro))
        except queue.Full:
            self.descartados += 1

    def agregar_audio(self, senal, pcm):
        """PCM int16 mono 48 kHz tal como llega del motor. Nunca bloquea."""
        if not self.activo or self._pcm is None:
            return
        if self._t_audio is None:
            self._t_audio = time.monotonic()
        try:
            self._pcm.write(pcm)
        except ValueError:          # el archivo se cerro justo ahora
            return
        self.audio_bytes += len(pcm)
        self.audio_senal = self.audio_senal or senal

    def detener(self):
        """Pide cerrar el archivo. No espera: mirar `terminado`."""
        if self.activo:
            self._fin = time.monotonic()
            while True:
                try:
                    self._cola.put_nowait(None)
                    return
                except queue.Full:      # hacer lugar tirando el cuadro mas viejo
                    try:
                        self._cola.get_nowait()
                    except queue.Empty:
                        pass

    def esperar(self, tiempo=30):
        if self._hilo:
            self._hilo.join(tiempo)

    def _agregar_pista_de_audio(self):
        """Mezcla el audio guardado (solo si hubo subportadora) con el video ya cerrado."""
        pcm, ruta = self._pcm, self._pcm_ruta
        if pcm is None:
            return
        pcm.close()
        self._pcm = None
        try:
            if not (self.audio_senal and self.audio_bytes and self._t_video and not self.error):
                return
            desfase = (self._t_audio or self._t_video) - self._t_video   # el audio empezo despues
            salida = self.ruta.with_suffix(".av.mp4")
            orden = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(self.ruta),
                     "-itsoffset", f"{desfase:.3f}", "-f", "s16le", "-ar", "48000", "-ac", "1",
                     "-i", str(ruta), "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                     "-c:a", "aac", "-b:a", "96k", "-shortest", str(salida)]
            r = subprocess.run(orden, stdin=subprocess.DEVNULL, capture_output=True)
            if r.returncode:
                self.audio_error = "No se pudo agregar el audio"
                salida.unlink(missing_ok=True)
            else:
                salida.replace(self.ruta)
        except OSError as e:
            self.audio_error = f"No se pudo agregar el audio: {e}"
        finally:
            ruta.unlink(missing_ok=True)

    # --- hilo escritor ---------------------------------------------------

    def _escribir(self, proc, fps):
        ultimo = None           # bytes del ultimo cuadro escrito
        siguiente = 0           # proximo casillero de tiempo a llenar
        t0 = None

        def escribir(datos, veces):
            nonlocal siguiente
            for _ in range(veces):
                proc.stdin.write(datos)
            siguiente += veces
            self.escritos += veces

        try:
            while True:
                item = self._cola.get()
                if item is None:
                    # rellenar hasta el instante en que se pidio parar
                    if ultimo is not None and t0 is not None:
                        faltan = int((self._fin - t0) * fps + 0.5) - siguiente
                        if faltan > 0:
                            escribir(ultimo, faltan)
                    break
                llegada, (norma, ancho, alto, rgb) = item
                if t0 is None:
                    t0 = self._t_video = llegada
                casillero = int((llegada - t0) * fps + 0.5)
                if casillero < siguiente:           # llegan mas cuadros que casilleros: sobra
                    self.descartados += 1
                    continue
                imagen = Image.frombuffer("RGB", (ancho, alto), rgb, "raw", "RGB", 0, 1)
                datos = imagen.resize((ANCHO, ALTO), Image.BILINEAR).tobytes()
                if ultimo is not None and casillero > siguiente:    # hueco: repetir el anterior
                    escribir(ultimo, casillero - siguiente)
                escribir(datos, 1)
                ultimo = datos
        except (BrokenPipeError, OSError, ValueError):
            pass
        finally:
            try:
                proc.stdin.close()
            except OSError:
                pass
            salida = proc.stderr.read().decode(errors="replace").strip()
            proc.stderr.close()
            if proc.wait() and not self.error:
                self.error = salida.splitlines()[-1] if salida else "ffmpeg terminó con error"
            self._fin = self._fin or time.monotonic()
            self._agregar_pista_de_audio()
            # si ffmpeg murio antes de que pidieran parar, vaciar la cola para no trabar a nadie
            try:
                while True:
                    self._cola.get_nowait()
            except queue.Empty:
                pass


def tiempo_texto(segundos):
    s = int(segundos)
    return f"{s // 60:02d}:{s % 60:02d}"


def tamano_texto(n):
    """12345678 -> '12 MB'"""
    for unidad in ("B", "KB", "MB"):
        if n < 1000:
            return f"{n:.0f} {unidad}"
        n /= 1000
    return f"{n:.1f} GB" if n < 100 else f"{n:.0f} GB"
