"""Maneja el motor en C: lo compila, lo arranca y habla su protocolo (ver motor/io/protocolo.h)."""
import math
import struct
from array import array
from collections import deque
import subprocess
import threading
from pathlib import Path

CARPETA = Path(__file__).resolve().parent.parent.parent / "motor"
BINARIO = CARPETA / "fpv_motor"
NORMAS = ("NTSC", "PAL")


def compilar():
    r = subprocess.run(["make", "-s", "-C", str(CARPETA)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("Could not build the engine:\n" + r.stderr)


def leer_mensajes(flujo):
    """Genera (tipo, datos) a partir de la salida del motor."""
    while True:
        cabecera = flujo.read(5)
        if len(cabecera) < 5:
            return
        tipo, largo = struct.unpack("<cI", cabecera)
        datos = flujo.read(largo)
        if len(datos) < largo:
            return
        yield tipo, datos


def video(datos):
    """Mensaje 'V' -> (norma, ancho, alto, bytes RGB)."""
    norma, ancho, alto = struct.unpack_from("<BHH", datos)
    return NORMAS[norma], ancho, alto, datos[5:]


def niveles(datos):
    """Mensaje 'N' -> {MHz: dB sobre el ruido}."""
    return {round(mhz): db for mhz, db in struct.iter_unpack("<ff", datos[1:])}


def calidad(datos):
    """Mensaje 'Q' -> (enganche de campos %, enganche de lineas %, SNR dB o None, campos perdidos,
    reduccion de ruido que se aplica: 0 nada, 1 suave, 2 fuerte)."""
    campos, lineas, snr, perdidos, ruido = struct.unpack("<BBfIB", datos)
    return campos, lineas, None if math.isnan(snr) else snr, perdidos, ruido


def espectro(datos):
    """Mensaje 'S' -> (modo: 0 vivo, 1 salto del escaner, 2 fin, 3 canal del medidor; centro MHz; indice; total; dB por bin)."""
    modo, centro, indice, total, n = struct.unpack_from("<BdBBH", datos)
    bins = array("f")
    bins.frombytes(datos[13:13 + 4 * n])
    return modo, centro, indice, total, bins


def afc(datos):
    """Mensaje 'A' -> (activo, corrimiento en Hz que se esta corrigiendo)."""
    activo, hz = struct.unpack("<Bf", datos)
    return bool(activo), hz


def grabacion(datos):
    """Mensaje 'R' -> (estado: 0 parada, 1 grabando, 2 error; bytes; bloques descartados; texto)."""
    estado, bytes_, descartados = struct.unpack_from("<BQI", datos)
    return estado, bytes_, descartados, datos[13:].decode(errors="replace")


class Motor:
    """Proceso del motor. Guarda solo lo ultimo recibido, asi la pantalla no se atrasa."""

    def __init__(self, argumentos):
        compilar()
        self.cuadro = None      # (norma, ancho, alto, rgb) pendiente de mostrar
        self.niveles = {}
        self.nivel = None       # (nivel medio, satura)
        self.calidad = None     # ver calidad(); None hasta el primer informe
        self.grabacion = (0, 0, 0, "")      # ver grabacion()
        self.espectro = None    # (centro MHz, dB por bin) de la ventana sintonizada, el ultimo
        self.espectros = 0      # cuantos llegaron
        self.espectros_canal = deque(maxlen=64)     # (centro MHz, dB por bin) de cada canal que mide el medidor
        self.afc = (False, 0.0)     # ver afc()
        self.barrido = []       # saltos [(centro MHz, dB por bin)] del escaneo en curso
        self.barrido_avance = (0, 0)    # (saltos hechos, total) del escaneo en curso
        self.barrido_listo = None   # saltos del ultimo escaneo terminado (None si se corto o fue vacio)
        self.barridos = 0       # cuantos escaneos terminaron o se cortaron
        self.error = ""
        self.cuadros = 0
        self.al_cuadro = []     # funciones que reciben cada cuadro (desde el hilo lector)
        self.al_audio = []      # funciones que reciben (hay subportadora, PCM int16 mono 48 kHz)
        self.audio_senal = False    # el motor detecta la subportadora (squelch abierto)
        self.audios = 0         # mensajes de audio recibidos
        self.proc = subprocess.Popen([str(BINARIO), *argumentos],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self._hilo = threading.Thread(target=self._leer, daemon=True)
        self._hilo.start()

    def _leer(self):
        for tipo, datos in leer_mensajes(self.proc.stdout):
            if tipo == b"V":
                self.cuadro = video(datos)
                self.cuadros += 1
                for f in self.al_cuadro:
                    f(self.cuadro)
            elif tipo == b"N":
                self.niveles.update(niveles(datos))
            elif tipo == b"E":
                self.nivel = struct.unpack("<f?", datos)
            elif tipo == b"Q":
                self.calidad = calidad(datos)
            elif tipo == b"S":
                self._espectro(espectro(datos))
            elif tipo == b"A":
                self.afc = afc(datos)
            elif tipo == b"R":
                self.grabacion = grabacion(datos)
            elif tipo == b"U":
                self.audio_senal = bool(datos[0])
                self.audios += 1
                for f in self.al_audio:
                    f(self.audio_senal, datos[1:])
            elif tipo == b"X":
                self.error = datos.decode(errors="replace")
        self.error = self.error or "the engine stopped"

    def _espectro(self, e):
        modo, centro, indice, total, bins = e
        if modo == 0:
            self.espectro = (centro, bins)
            self.espectros += 1
        elif modo == 3:         # canal medido por el medidor, sin cortar el video
            self.espectros_canal.append((centro, bins))
        elif modo == 1:
            if indice == 0:
                self.barrido = []
            self.barrido.append((centro, bins))
            self.barrido_avance = (indice + 1, total)
        else:                   # fin: completo si se hicieron todos los saltos
            self.barrido_listo = self.barrido if total and indice >= total else None
            self.barrido = []
            self.barrido_avance = (0, 0)
            self.barridos += 1

    def escanear(self, auto=False):
        """Pide un escaneo de la banda; con auto el motor lo rechaza si hay video."""
        self.orden("escanear", *(("auto",) if auto else ()))

    def orden(self, *partes):
        try:
            self.proc.stdin.write((" ".join(map(str, partes)) + "\n").encode())
            self.proc.stdin.flush()
        except (BrokenPipeError, ValueError):
            pass

    def grabar_iq(self, ruta=None):
        """Empieza a grabar IQ en ruta (.sigmf-data), o corta si no se da ruta."""
        if ruta:
            self.orden("grabar_iq", ruta)
        else:
            self.orden("grabar_iq")

    def cerrar(self):
        self.orden("salir")
        try:
            self.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait()
        self._hilo.join(1)
        for flujo in (self.proc.stdin, self.proc.stdout):
            try:
                flujo.close()
            except (OSError, ValueError):
                pass
