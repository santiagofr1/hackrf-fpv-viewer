"""Maneja el motor en C: lo compila, lo arranca y habla su protocolo (ver motor/io/protocolo.h)."""
import math
import struct
import subprocess
import threading
from pathlib import Path

CARPETA = Path(__file__).resolve().parent.parent.parent / "motor"
BINARIO = CARPETA / "fpv_motor"
NORMAS = ("NTSC", "PAL")


def compilar():
    r = subprocess.run(["make", "-s", "-C", str(CARPETA)], capture_output=True, text=True)
    if r.returncode:
        raise SystemExit("No se pudo compilar el motor:\n" + r.stderr)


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
    """Mensaje 'Q' -> (enganche de campos %, enganche de lineas %, SNR dB o None, campos perdidos)."""
    campos, lineas, snr, perdidos = struct.unpack("<BBfI", datos)
    return campos, lineas, None if math.isnan(snr) else snr, perdidos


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
        self.error = ""
        self.cuadros = 0
        self.al_cuadro = []     # funciones que reciben cada cuadro (desde el hilo lector)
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
            elif tipo == b"R":
                self.grabacion = grabacion(datos)
            elif tipo == b"X":
                self.error = datos.decode(errors="replace")
        self.error = self.error or "el motor se cerro"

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
