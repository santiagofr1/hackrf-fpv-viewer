#!/usr/bin/env python3
"""Pruebas del motor con senal sintetica: python3 tests/test_motor.py"""
import io
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.nucleo import motor  # noqa: E402
from tests.senal import BARRAS, generar  # noqa: E402


def decodificar(iq):
    with tempfile.NamedTemporaryFile() as f:
        iq.tofile(f.name)
        salida = subprocess.run([str(motor.BINARIO), "-a", f.name, "-r"],
                                capture_output=True, check=True, timeout=60).stdout
    return [motor.video(d) for t, d in motor.leer_mensajes(io.BytesIO(salida)) if t == b"V"]


class Motor(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        motor.compilar()

    def revisar(self, norma, alto_esperado, ruido=0.0, tolerancia=30):
        cuadros = decodificar(generar(norma, ruido=ruido))
        campos = 0.2 * (50 if norma == "PAL" else 59.94)
        self.assertGreaterEqual(len(cuadros), campos - 3, "se pierden campos")
        for nombre, ancho, alto, rgb in cuadros[1:]:
            self.assertEqual((nombre, ancho, alto), (norma, 640, alto_esperado))
            img = np.frombuffer(rgb, np.uint8).reshape(alto, ancho, 3).astype(float)
            for i, barra in enumerate(BARRAS):
                visto = img[60:200, i * 80 + 25:i * 80 + 55].mean((0, 1))
                np.testing.assert_allclose(visto, np.array(barra) * 255, atol=tolerancia,
                                           err_msg=f"{norma}, barra {i}")

    def test_pal(self):
        self.revisar("PAL", 288)

    def test_ntsc(self):
        self.revisar("NTSC", 240)

    def test_con_ruido(self):
        self.revisar("PAL", 288, ruido=0.25, tolerancia=45)

    def test_solo_ruido_no_inventa_video(self):
        ruido = np.random.default_rng(2).normal(0, 20, 6_400_000).astype(np.int8)
        self.assertEqual(decodificar(ruido), [])


if __name__ == "__main__":
    unittest.main()
