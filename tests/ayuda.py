"""Piezas comunes de las pruebas: correr el motor sobre una senal y falsificar ffmpeg."""
import io
import os
import stat
import subprocess
import tempfile
from pathlib import Path

from app.nucleo import motor

RAIZ = Path(__file__).resolve().parent.parent


def mensajes(iq, *extra):
    """Corre el motor (sin esperas) sobre un arreglo int8 y devuelve [(tipo, datos)]."""
    with tempfile.NamedTemporaryFile() as f:
        iq.tofile(f.name)
        salida = subprocess.run([str(motor.BINARIO), "-a", f.name, "-r", *extra],
                                capture_output=True, check=True, timeout=60).stdout
    return list(motor.leer_mensajes(io.BytesIO(salida)))


def informes_calidad(iq):
    return [motor.calidad(d) for t, d in mensajes(iq) if t == b"Q"]


def ffmpeg_falso(carpeta, demora=0):
    """Un 'ffmpeg' que guarda en el archivo de salida los bytes crudos que recibe."""
    ruta = Path(carpeta) / "ffmpeg"
    ruta.write_text('#!/bin/sh\nfor a; do last="$a"; done\n'
                    f'sleep {demora}\nexec cat > "$last"\n')
    ruta.chmod(ruta.stat().st_mode | stat.S_IEXEC)
    return carpeta


def con_ffmpeg(carpeta):
    """Entorno con el ffmpeg falso (y solo ese) al principio del PATH."""
    return dict(os.environ, PATH=f"{carpeta}{os.pathsep}{os.environ['PATH']}")
