#!/usr/bin/env python3
"""Live analog FPV video viewer (PAL/NTSC, colour) for a HackRF. Receive only.

Keys: 1-8 channel of the band | left/right: fine tune 1 MHz
      up/down: gain | s: save a snapshot
      r: record video (mp4, needs ffmpeg) | q: quit

The picture (full frame), colour, noise reduction, audio and AFC are automatic. The waterfall at
the bottom is always on (Window / Band views); with no video the band is scanned every few seconds.

Without a window (for tests and remote use), with --sin-ventana ACTION:
      medir     measure every channel of the band and print a table
      calidad   print lock and SNR for -n seconds
      video     record -n seconds to mp4
      iq        record -n seconds of raw IQ (SigMF)
      fotos     save -n frames as PNG
      audio     save -n seconds of the audio subcarrier as WAV
      escanear  scan the whole band and print the video signals found

The last used values (frequency, band, format, gain) are remembered in
~/.config/hackrf-fpv-viewer/ajustes.json; command line options win.
"""
import argparse
import sys

from app.nucleo import ajustes
from app.nucleo.motor import Motor

DEINT = ("campo", "bob", "cuadro")      # el indice es el modo del motor (motor/dsp/cuadro.h)
RUIDOS = ("nada", "suave", "fuerte", "auto")


def leer_argumentos(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-f", "--freq", type=int, help="MHz (default: the last one, or 5658 = R1)")
    ap.add_argument("-l", "--lna", type=int, help="0-40, in steps of 8")
    ap.add_argument("-g", "--vga", type=int, help="0-62, in steps of 2")
    ap.add_argument("--norma", choices=("auto", "pal", "ntsc"), help="video format")
    ap.add_argument("--sin-color", action="store_true", help="black and white picture (for tests)")
    ap.add_argument("--sin-amp", action="store_true",
                    help="turn the HackRF RF amplifier off (on by default; off if a near drone saturates)")
    ap.add_argument("--filtro", type=float, default=7.0, metavar="MHZ",
                    help="for tests. IQ filter before the FM demodulator, MHz each side of the carrier "
                         "(2-9.5, default 7; wider passes more of a wide signal and also more noise)")
    ap.add_argument("--sin-afc", action="store_true", help="turn the automatic frequency correction (AFC) off (for tests)")
    ap.add_argument("--archivo", help="play an IQ capture (.bin, .sigmf-data or "
                                      ".sigmf-meta, 20 MS/s) instead of the HackRF")
    ap.add_argument("--deint", choices=DEINT, default="cuadro",
                    help="for tests. picture: campo (field, lowest latency), bob or cuadro "
                         "(full frame, motion-adaptive weave; default)")
    ap.add_argument("--ruido", choices=RUIDOS, default="auto",
                    help="for tests. temporal noise reduction: nada (none), suave (light), fuerte "
                         "(strong) or auto (the engine picks from the SNR; default)")
    ap.add_argument("--deenfasis", action="store_true",
                    help="for tests. video de-emphasis (VTX with pre-emphasis)")
    ap.add_argument("--audio", action="store_true", help="(no effect: audio is always on)")
    ap.add_argument("--subportadora", choices=("auto", "6.5", "6.0", "5.5"), default="auto",
                    help="MHz above the video carrier; auto tries all three (default)")
    ap.add_argument("--invertir", action="store_true", help="if it never locks, try this")
    ap.add_argument("--sin-ajustes", action="store_true",
                    help="do not read or save the remembered settings")
    sv = ap.add_argument_group("without a window")
    sv.add_argument("--sin-ventana", metavar="ACCION",
                    choices=("medir", "calidad", "video", "iq", "fotos", "escanear", "audio"),
                    help="medir | calidad | video | iq | fotos | escanear | audio (see above)")
    sv.add_argument("-n", "--cantidad", type=float, default=5,
                    help="seconds (calidad, video, iq, audio) or frames (fotos); default 5")
    sv.add_argument("--banda", help="medir: R, A, B, E, F or todas (all; default: the last one)")
    sv.add_argument("--salida", help="destination folder (default: grabaciones/ or capturas/); audio: or a .wav file")
    return ap.parse_args(argv)


def resolver_ajustes(a):
    """Ajustes recordados, pisados por lo que se pidio en la linea de comandos."""
    cfg = ajustes.POR_DEFECTO.copy() if a.sin_ajustes else ajustes.cargar()
    norma = {"auto": "Auto", "pal": "PAL", "ntsc": "NTSC"}.get(a.norma)
    for clave, valor in (("freq", a.freq), ("lna", a.lna), ("vga", a.vga), ("norma", norma)):
        if valor is not None:
            cfg[clave] = valor
    if a.freq is not None:
        from app.nucleo.canales import banda_de
        cfg["banda"] = banda_de(a.freq)
    return cfg


def argumentos_motor(a, cfg, archivo=None):
    """Linea de comandos del motor para estos ajustes y opciones."""
    argumentos = ["-f", str(cfg["freq"]), "-l", str(cfg["lna"]), "-g", str(cfg["vga"])]
    if archivo:
        argumentos += ["-a", str(archivo)]
    if a.sin_amp:
        argumentos += ["-P", "0"]
    if a.filtro != 7.0:
        argumentos += ["-B", f"{a.filtro:g}"]
    if a.invertir:
        argumentos.append("-i")
    if not a.sin_afc:
        argumentos.append("-A")
    argumentos += ["-d", str(DEINT.index(a.deint)), "-n", str(RUIDOS.index(a.ruido))]
    if a.deenfasis:
        argumentos.append("-e")
    if a.sin_color:
        argumentos.append("-C")
    if a.sin_ventana == "audio":        # en la ventana el audio lo prende ella
        argumentos += ["-U", "0" if a.subportadora == "auto" else a.subportadora]
    return argumentos


def main(argv=None):
    a = leer_argumentos(argv)
    cfg = resolver_ajustes(a)

    archivo = None
    if a.archivo:
        from app.grabacion import sigmf
        try:
            archivo, mhz = sigmf.resolver(a.archivo)
        except sigmf.ErrorCaptura as e:
            sys.exit(str(e))
        if mhz and a.freq is None:      # la captura sabe en que frecuencia se grabo
            from app.nucleo.canales import banda_de
            cfg["freq"], cfg["banda"] = mhz, banda_de(mhz)

    argumentos = argumentos_motor(a, cfg, archivo)

    if a.sin_ventana:                   # este camino no importa tkinter
        from app import cli
        sys.exit(cli.correr(a, cfg, argumentos))

    from app.ui.ventana import Ventana
    motor = Motor(argumentos)
    guardar = not a.sin_ajustes
    try:
        Ventana(motor, cfg, con_archivo=bool(archivo), guardar=guardar,
                subportadora=a.subportadora, afc=not a.sin_afc).correr()
    except KeyboardInterrupt:
        pass
    finally:
        motor.cerrar()


if __name__ == "__main__":
    main()
