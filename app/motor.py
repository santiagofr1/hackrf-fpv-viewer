"""Maneja el motor en C: lo compila, lo arranca y habla su protocolo (ver motor/protocolo.h)."""
import struct
import subprocess
import threading
from pathlib import Path

CARPETA = Path(__file__).resolve().parent.parent / "motor"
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


class Motor:
    """Proceso del motor. Guarda solo lo ultimo recibido, asi la pantalla no se atrasa."""

    def __init__(self, argumentos):
        compilar()
        self.cuadro = None      # (norma, ancho, alto, rgb) pendiente de mostrar
        self.niveles = {}
        self.nivel = None       # (nivel medio, satura)
        self.error = ""
        self.cuadros = 0
        self.proc = subprocess.Popen([str(BINARIO), *argumentos],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        threading.Thread(target=self._leer, daemon=True).start()

    def _leer(self):
        for tipo, datos in leer_mensajes(self.proc.stdout):
            if tipo == b"V":
                self.cuadro = video(datos)
                self.cuadros += 1
            elif tipo == b"N":
                self.niveles.update(niveles(datos))
            elif tipo == b"E":
                self.nivel = struct.unpack("<f?", datos)
            elif tipo == b"X":
                self.error = datos.decode(errors="replace")
        self.error = self.error or "el motor se cerro"

    def orden(self, *partes):
        try:
            self.proc.stdin.write((" ".join(map(str, partes)) + "\n").encode())
            self.proc.stdin.flush()
        except (BrokenPipeError, ValueError):
            pass

    def cerrar(self):
        self.orden("salir")
        try:
            self.proc.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.proc.kill()
