"""Reproduce el audio que manda el motor (PCM int16, mono, 48 kHz) con pw-play o aplay.

Sin dependencias: el PCM va por una tuberia al reproductor. Para no sumar retardo la tuberia se
achica y, si el reproductor se atrasa, se tiran los trozos viejos en vez de acumularlos.
"""
import collections
import fcntl
import shutil
import subprocess
import threading

FRECUENCIA = 48000
MAX_TROZOS = 12             # unos 24 ms: el motor manda un trozo cada 2 ms
F_SETPIPE_SZ = 1031         # fcntl de Linux: achicar la tuberia (si no son 64 KB = 0.7 s)


def comando_por_defecto():
    """Linea de comandos del reproductor disponible (con buffer chico), o None."""
    if shutil.which("pw-play"):
        return ["pw-play", "--rate=48000", "--channels=1", "--format=s16", "--latency=30ms", "-"]
    if shutil.which("aplay"):
        return ["aplay", "-q", "-t", "raw", "-f", "S16_LE", "-r", "48000", "-c", "1",
                "--buffer-time=40000", "--period-time=10000", "-"]
    return None


class Reproductor:
    def __init__(self, comando=None):
        self.comando = comando or comando_por_defecto()
        self.proc = None
        self.error = ""
        self.descartados = 0        # trozos tirados porque el reproductor no daba abasto
        self._cola = collections.deque()
        self._hay = threading.Condition()
        self._hilo = None
        self._corriendo = False

    @property
    def activo(self):
        return self._corriendo

    def iniciar(self):
        """Arranca el reproductor. Devuelve False (y deja `error`) si no hay con que."""
        if self._corriendo:
            return True
        if not self.comando:
            self.error = "Falta pw-play o aplay para el audio"
            return False
        try:
            self.proc = subprocess.Popen(self.comando, stdin=subprocess.PIPE,
                                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except OSError as e:
            self.error = f"No se pudo abrir el audio: {e.strerror or e}"
            return False
        try:
            fcntl.fcntl(self.proc.stdin.fileno(), F_SETPIPE_SZ, 4096)
        except OSError:
            pass
        self.error = ""
        self._cola.clear()
        self._corriendo = True
        self._hilo = threading.Thread(target=self._escribir, daemon=True)
        self._hilo.start()
        return True

    def escribir(self, pcm):
        """Encola un trozo de PCM. Nunca bloquea: llamar desde el hilo lector del motor."""
        if not self._corriendo:
            return
        with self._hay:
            self._cola.append(pcm)
            while len(self._cola) > MAX_TROZOS:
                self._cola.popleft()
                self.descartados += 1
            self._hay.notify()

    def detener(self):
        if self.proc is None:
            return
        with self._hay:
            self._corriendo = False
            self._hay.notify()
        if self._hilo:
            self._hilo.join(1)
        try:
            self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.terminate()
            self.proc.wait(timeout=2)
        except (subprocess.TimeoutExpired, OSError):
            self.proc.kill()
            self.proc.wait()
        self.proc = None

    def _escribir(self):
        while True:
            with self._hay:
                while self._corriendo and not self._cola:
                    self._hay.wait()
                if not self._corriendo:
                    return
                trozo = self._cola.popleft()
            try:
                self.proc.stdin.write(trozo)
                self.proc.stdin.flush()
            except (BrokenPipeError, OSError, ValueError):
                self.error = "El reproductor de audio se cerró"
                self._corriendo = False
                return
