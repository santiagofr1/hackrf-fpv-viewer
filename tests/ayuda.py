"""Piezas comunes de las pruebas: correr el motor sobre una senal y falsificar ffmpeg."""
import io
import os
import stat
import subprocess
import tempfile
from pathlib import Path

import numpy as np

from app.nucleo import motor

RAIZ = Path(__file__).resolve().parent.parent


def mensajes(iq, *extra):
    """Corre el motor (sin esperas) sobre un arreglo int8 y devuelve [(tipo, datos)]."""
    with tempfile.NamedTemporaryFile() as f:
        iq.tofile(f.name)
        salida = subprocess.run([str(motor.BINARIO), "-a", f.name, "-r", *extra],
                                capture_output=True, check=True, timeout=60).stdout
    return list(motor.leer_mensajes(io.BytesIO(salida)))


def cuadros(iq, *extra):
    """Imagenes 'V' que saca el motor: [arreglo (alto, ancho, 3)]."""
    return [np.frombuffer(d[5:], np.uint8).reshape(motor.video(d)[2], motor.video(d)[1], 3)
            for t, d in mensajes(iq, *extra) if t == b"V"]


def audio_pcm(iq, *extra):
    """Audio 'U' del motor: (PCM int16 concatenado, [portadora detectada en cada trozo])."""
    pcm, senal = [], []
    for t, d in mensajes(iq, *extra):
        if t == b"U":
            senal.append(d[0])
            pcm.append(np.frombuffer(d[1:], "<i2"))
    return (np.concatenate(pcm) if pcm else np.zeros(0, np.int16)), senal


def informes_calidad(iq):
    return informes_calidad_con(iq)


def informes_calidad_con(iq, *extra):
    """Informes 'Q' de calidad (ver motor.calidad) corriendo el motor con esas opciones."""
    return [motor.calidad(d) for t, d in mensajes(iq, *extra) if t == b"Q"]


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


# --- espectro y banda sinteticos (lo mismo que calcula el motor, con numpy) ---

N_FFT = 1024
VENTANA = 0.5 - 0.5 * np.cos(2 * np.pi * np.arange(N_FFT) / N_FFT)


def espectro_numpy(iq):
    """dB respecto de plena escala por bin (fftshift), promediando todos los segmentos."""
    z = iq[::2].astype(float) + 1j * iq[1::2]
    seg = z[:len(z) // N_FFT * N_FFT].reshape(-1, N_FFT)
    seg = seg - seg.mean(1, keepdims=True)
    p = (np.abs(np.fft.fft(seg * VENTANA, axis=1)) ** 2).mean(0) / (VENTANA.sum() ** 2 * 128 ** 2)
    return 10 * np.log10(np.fft.fftshift(p) + 1e-20)


def saltos_numpy(portadoras, ini=5620, fin=5960, paso=12, **kw):
    """Lo que mediria el escaner en una banda con esas portadoras: [(centro, dB x 1024)]."""
    from tests.senal import banda
    n = int(np.ceil((fin - ini) / paso))
    return [(ini + paso / 2 + k * paso,
             list(espectro_numpy(banda(ini + paso / 2 + k * paso, portadoras, 0.002, **kw))))
            for k in range(n)]
