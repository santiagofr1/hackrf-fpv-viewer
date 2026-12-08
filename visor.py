#!/usr/bin/env python3
"""Visor en vivo de video FPV analogico (PAL/NTSC, a color) con un HackRF. Solo recibe.

Teclas: 1-8 canal de la banda | flechas izq/der: sintonia fina 1 MHz
        arriba/abajo: ganancia | c: color si/no | s: guardar foto
        e: escanear la banda (corta el video ~1 s) | a: AFC si/no | p: panel de espectro
        d: imagen Campo / Bob / Cuadro | n: reduccion de ruido Nada / Suave / Fuerte
        m: audio de la subportadora si/no
        r: grabar video (mp4, hace falta ffmpeg) | i: grabar IQ (SigMF) | q: salir

Sin ventana (para pruebas y uso remoto), con --sin-ventana ACCION:
        medir     mide cada canal de la banda y muestra una tabla
        calidad   muestra enganche y SNR durante -n segundos
        video     graba -n segundos a mp4
        iq        graba -n segundos de IQ crudo (SigMF)
        fotos     guarda -n cuadros como PNG
        audio     guarda -n segundos del audio de la subportadora como WAV
        escanear  escanea toda la banda y muestra las senales de video encontradas

Lo ultimo usado (frecuencia, banda, formato, ganancia, color) se recuerda en
~/.config/hackrf-fpv-viewer/ajustes.json; las opciones de la linea de comandos mandan.
"""
import argparse
import sys

from app.nucleo import ajustes
from app.nucleo.motor import Motor


def leer_argumentos(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-f", "--freq", type=int, help="MHz (default: la ultima, o 5658 = R1)")
    ap.add_argument("-l", "--lna", type=int, help="0-40, de a 8")
    ap.add_argument("-g", "--vga", type=int, help="0-62, de a 2")
    ap.add_argument("--norma", choices=("auto", "pal", "ntsc"), help="formato de video")
    ap.add_argument("--sin-color", action="store_true", help="imagen en blanco y negro")
    ap.add_argument("--sin-afc", action="store_true", help="no corregir el corrimiento de frecuencia")
    ap.add_argument("--archivo", help="reproducir una captura IQ (.bin, .sigmf-data o "
                                      ".sigmf-meta, 16 MS/s) en vez del HackRF")
    ap.add_argument("--deint", choices=("campo", "bob", "cuadro"),
                    help="imagen: campo (menor latencia), bob o cuadro completo (tejido con movimiento)")
    ap.add_argument("--ruido", choices=("nada", "suave", "fuerte"), help="reduccion de ruido temporal")
    ap.add_argument("--deenfasis", action="store_true", help="desenfasis de video (VTX con preenfasis)")
    ap.add_argument("--audio", action="store_true", help="prender el audio de la subportadora")
    ap.add_argument("--subportadora", choices=("6.5", "6.0", "5.5"), help="MHz sobre la portadora de video")
    ap.add_argument("--invertir", action="store_true", help="si no engancha nunca, probar esto")
    ap.add_argument("--sin-ajustes", action="store_true",
                    help="no leer ni guardar los ajustes recordados")
    sv = ap.add_argument_group("sin ventana")
    sv.add_argument("--sin-ventana", metavar="ACCION",
                    choices=("medir", "calidad", "video", "iq", "fotos", "escanear", "audio"),
                    help="medir | calidad | video | iq | fotos | escanear | audio (ver arriba)")
    sv.add_argument("-n", "--cantidad", type=float, default=5,
                    help="segundos (calidad, video, iq, audio) o cuadros (fotos); default 5")
    sv.add_argument("--banda", help="medir: R, A, B, E, F o todas (default: la ultima)")
    sv.add_argument("--salida", help="carpeta de destino (default: grabaciones/ o capturas/); audio: o un archivo .wav")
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
    for clave, valor in (("deint", a.deint), ("ruido", a.ruido)):
        if valor is not None:
            cfg[clave] = valor.capitalize()
    if a.subportadora:
        cfg["subportadora"] = a.subportadora
    if a.deenfasis:
        cfg["deenfasis"] = True
    if a.audio:
        cfg["audio"] = True
    if a.sin_color:
        cfg["color"] = False
    if a.sin_afc:
        cfg["afc"] = False
    return cfg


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

    argumentos = ["-f", str(cfg["freq"]), "-l", str(cfg["lna"]), "-g", str(cfg["vga"])]
    if archivo:
        argumentos += ["-a", str(archivo)]
    if a.invertir:
        argumentos.append("-i")
    if cfg["afc"]:
        argumentos.append("-A")
    argumentos += ["-d", str(ajustes.DEINT.index(cfg["deint"])), "-n", str(ajustes.RUIDOS.index(cfg["ruido"]))]
    if cfg["deenfasis"]:
        argumentos.append("-e")
    if a.sin_ventana == "audio":
        argumentos += ["-U", cfg["subportadora"]]

    if a.sin_ventana:                   # este camino no importa tkinter
        from app import cli
        sys.exit(cli.correr(a, cfg, argumentos))

    from app.ui.ventana import Ventana
    motor = Motor(argumentos)
    guardar = not a.sin_ajustes
    try:
        Ventana(motor, cfg, con_archivo=bool(archivo), guardar=guardar).correr()
    except KeyboardInterrupt:
        pass
    finally:
        motor.cerrar()


if __name__ == "__main__":
    main()
