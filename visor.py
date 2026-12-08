#!/usr/bin/env python3
"""Visor en vivo de video FPV analogico (PAL/NTSC, a color) con un HackRF. Solo recibe.

Teclas: 1-8 canal de la banda | flechas izq/der: sintonia fina 1 MHz
        arriba/abajo: ganancia | c: color si/no | s: guardar foto | q: salir
"""
import argparse

from app.motor import Motor
from app.ventana import Ventana


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-f", "--freq", type=int, default=5658, help="MHz (default 5658 = R1)")
    ap.add_argument("-l", "--lna", type=int, default=32, help="0-40, de a 8")
    ap.add_argument("-g", "--vga", type=int, default=22, help="0-62, de a 2")
    ap.add_argument("--archivo", help="reproducir una captura IQ de 16 MS/s en vez del HackRF")
    ap.add_argument("--invertir", action="store_true", help="si no engancha nunca, probar esto")
    a = ap.parse_args()

    argumentos = ["-f", str(a.freq), "-l", str(a.lna), "-g", str(a.vga)]
    if a.archivo:
        argumentos += ["-a", a.archivo]
    if a.invertir:
        argumentos.append("-i")
    motor = Motor(argumentos)
    try:
        Ventana(motor, a.freq, a.lna, a.vga).correr()
    except KeyboardInterrupt:
        pass
    finally:
        motor.cerrar()


if __name__ == "__main__":
    main()
