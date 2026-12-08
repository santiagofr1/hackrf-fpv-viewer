#!/usr/bin/env python3
"""Pruebas de la fase 3 con senal sintetica (cuadro completo, reduccion de ruido, audio de la
subportadora, grabacion con audio): python3 tests/test_fase3.py"""
import ctypes
import functools
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import unittest.mock
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.nucleo import ajustes, motor  # noqa: E402
from app.nucleo.audio import Reproductor  # noqa: E402
from app.grabacion import mp4 as G  # noqa: E402
from tests import ayuda, senal  # noqa: E402
from tests.senal import BARRAS  # noqa: E402

VISOR = str(ayuda.RAIZ / "visor.py")
CAMPO, BOB, CUADRO = "0", "1", "2"
ALTO = {"PAL": 288, "NTSC": 240}


@functools.lru_cache(maxsize=None)
def gen(norma, segundos, escena=None, ruido=0.0, audio=None):
    return senal.generar(norma, segundos, ruido=ruido, escena=escena, audio=audio)


def frames(norma, escena, modo=CAMPO, segundos=0.3, ruido=0.0, nivel="0", extra=()):
    return ayuda.cuadros(gen(norma, segundos, escena, ruido), "-d", modo, "-n", nivel, *extra)


def peine(f, filas):
    """Cuanto difiere cada fila de la media de sus vecinas, por columna (mide el peinado)."""
    g = f[:, :, 1].astype(float)[filas]
    return np.abs(g[1:-1] - (g[:-2] + g[2:]) / 2).mean(0)


class OrdenDeLasLineas(unittest.TestCase):
    """El motor sabe que campo es de arriba y de abajo y arma el cuadro en orden."""

    @classmethod
    def setUpClass(cls):
        motor.compilar()

    def test_campo_es_como_siempre(self):
        for norma in ("PAL", "NTSC"):
            fs = frames(norma, senal.escena_rayas)
            self.assertGreater(len(fs), 10)
            self.assertTrue(all(f.shape == (ALTO[norma], 640, 3) for f in fs), norma)

    def test_bob_y_cuadro_duplican_el_alto(self):
        for norma in ("PAL", "NTSC"):
            for modo in (BOB, CUADRO):
                fs = frames(norma, senal.escena_rayas, modo)
                self.assertGreater(len(fs), 10)
                self.assertTrue(all(f.shape == (2 * ALTO[norma], 640, 3) for f in fs), (norma, modo))

    def test_cuadro_pone_cada_linea_en_su_fila(self):
        # lineas de 1 fila en las filas 0 y 3 de cada 8: una es del campo de arriba y la otra
        # del de abajo; si se mezclara el orden o la paridad, caerian en otras filas
        for norma in ("PAL", "NTSC"):
            f = frames(norma, senal.escena_rayas, CUADRO)[-1][:, 300, 0].astype(int)
            esperadas = np.isin(np.arange(len(f)) % 8, (0, 3))
            claras = f > 150
            zona = slice(60, len(f) - 60)
            self.assertTrue((claras[zona] == esperadas[zona]).all(), (norma, np.where(claras != esperadas)[0]))

    def test_cuadro_en_una_escena_quieta_recupera_el_detalle_y_bob_no(self):
        # filas pares claras e impares oscuras: el cuadro las conserva, el bob las promedia
        f = frames("PAL", senal.escena_filas, CUADRO)[-1][100:300, 300, 0].astype(int)
        self.assertGreater(f[0::2].mean() - f[1::2].mean(), 150)
        arriba = [b[100:300, 300, 0].astype(int) for b in frames("PAL", senal.escena_filas, BOB)]
        self.assertTrue(all(abs(x[0::2].mean() - x[1::2].mean()) < 90 for x in arriba[1:]))

    def test_con_movimiento_no_hay_peinado(self):
        norma = "PAL"
        movil = senal.escena_movil
        cuadro = frames(norma, movil, CUADRO, 0.5)
        for f in cuadro[6:12]:
            self.assertLess(peine(f, slice(180, 380)).max(), 25, "peinado en el borde de la caja")
        # el tejido ingenuo (dos campos seguidos sin mirar el movimiento) peina a lo grande
        campos = frames(norma, movil, CAMPO, 0.5)
        ingenuo = np.zeros((576, 640, 3), np.uint8)
        ingenuo[0::2], ingenuo[1::2] = campos[8], campos[9]
        self.assertGreater(peine(ingenuo, slice(180, 380)).max(), 60)

    def test_bob_no_peina_ni_agrega_retardo(self):
        # un cuadro por campo, igual que en modo campo
        n_campo = len(frames("PAL", senal.escena_movil, CAMPO, 0.5))
        n_bob = len(frames("PAL", senal.escena_movil, BOB, 0.5))
        n_cuadro = len(frames("PAL", senal.escena_movil, CUADRO, 0.5))
        self.assertEqual(n_campo, n_bob)
        self.assertEqual(n_campo, n_cuadro)

    def test_modo_por_defecto_no_cambia_nada(self):
        iq = gen("PAL", 0.3)
        a = ayuda.mensajes(iq)
        b = ayuda.mensajes(iq, "-d", "0", "-n", "0")
        self.assertEqual([d for t, d in a if t == b"V"], [d for t, d in b if t == b"V"])

    def test_primer_campo_sin_historia_sale_como_bob(self):
        fs = frames("PAL", senal.escena_rayas, CUADRO)
        self.assertEqual(fs[0].shape[0], 576)       # no espera un campo anterior para mostrar algo


class ReduccionDeRuido(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        motor.compilar()

    @staticmethod
    def medir(fs, ultimos=8):
        desvios, mse = [], []
        for f in fs[-ultimos:]:
            img = f.astype(float)
            for i, b in enumerate(BARRAS):
                r = img[60:200, i * 80 + 25:i * 80 + 55]
                desvios.append(r.std((0, 1)).mean())
                mse.append(((r - np.array(b) * 255) ** 2).mean())
        return np.mean(desvios), 10 * np.log10(255 ** 2 / np.mean(mse))

    def test_baja_el_ruido_en_las_barras_planas(self):
        for ruido in (0.25, 0.3):
            res = {n: self.medir(frames("PAL", None, CAMPO, 0.5, ruido, n)) for n in "012"}
            print(f"\n  ruido {ruido}: desvio / PSNR  nada {res['0'][0]:.1f} / {res['0'][1]:.1f} dB,"
                  f"  suave {res['1'][0]:.1f} / {res['1'][1]:.1f} dB,"
                  f"  fuerte {res['2'][0]:.1f} / {res['2'][1]:.1f} dB")
            self.assertLess(res["1"][0], 0.75 * res["0"][0])
            self.assertLess(res["2"][0], 0.55 * res["0"][0])
            self.assertLess(res["2"][0], res["1"][0])
            self.assertGreater(res["1"][1], res["0"][1] + 2.5)
            self.assertGreater(res["2"][1], res["0"][1] + 4)

    def test_sin_ruido_no_cambia_los_colores(self):
        for n in "12":
            fs = frames("PAL", None, CAMPO, 0.3, 0.0, n)
            for f in fs[5:]:
                for i, b in enumerate(BARRAS):
                    visto = f[60:200, i * 80 + 25:i * 80 + 55].astype(float).mean((0, 1))
                    np.testing.assert_allclose(visto, np.array(b) * 255, atol=30)

    def test_lo_que_se_mueve_no_deja_estela(self):
        for ruido in (0.0, 0.25):
            for n in "12":
                restos = []
                for f in frames("PAL", senal.escena_movil, CAMPO, 0.6, ruido, n)[4:]:
                    perfil = f[90:190, :, 1].astype(float).mean(0)
                    claros = np.where(perfil > 140)[0]
                    if len(claros) < 40 or not 90 < claros[0] < 560:
                        continue
                    restos.append(perfil[claros[0] - 60:claros[0] - 4].mean() - np.median(perfil[:60]))
                self.assertGreater(len(restos), 10)
                self.assertLess(abs(np.mean(restos)), 5, f"estela con ruido {ruido}, nivel {n}")

    def test_no_pierde_sincronismo_ni_campos(self):
        base = len(frames("PAL", None, CAMPO, 0.5, 0.25, "0"))
        for n in "12":
            self.assertGreaterEqual(len(frames("PAL", None, CAMPO, 0.5, 0.25, n)), base - 1)

    def test_con_cuadro_completo(self):
        fs = frames("PAL", None, CUADRO, 0.5, 0.25, "2")
        self.assertTrue(all(f.shape[0] == 576 for f in fs))
        self.assertLess(self.medir(fs)[0], 0.6 * self.medir(frames("PAL", None, CUADRO, 0.5, 0.25, "0"))[0])

    def test_rellena_lineas_sin_sync(self):
        # una linea con el sync pisado por ruido fuerte se reemplaza con la del campo anterior
        iq = gen("PAL", 0.4).copy()
        rng = np.random.default_rng(5)
        for k in range(3):      # a unos 150 ms, tres lineas seguidas de ruido puro
            ini = (int(0.15 * 20e6) + 80 * 1280 + k * 1280) * 2     # una linea PAL: 1280 muestras
            iq[ini:ini + 2 * 1280] = rng.integers(-100, 100, 2 * 1280)
        sin = ayuda.cuadros(iq, "-n", "0")
        con = ayuda.cuadros(iq, "-n", "2")
        malas = lambda fs: max(np.abs(np.diff(f[:, :, 1].astype(float), axis=0)).max() for f in fs[5:12])  # noqa
        self.assertLess(malas(con), malas(sin))


class RuidoAutomatico(unittest.TestCase):
    """-n 3 (lo que usa la interfaz): el motor elige Nada, Suave o Fuerte segun la SNR medida.
    Con la senal sintetica: ruido 0.03 da ~35 dB (un dron real limpio da 36-38), 0.1 da ~25 dB y
    0.25 da ~17 dB."""

    @classmethod
    def setUpClass(cls):
        motor.compilar()
        cls.tmp = tempfile.TemporaryDirectory()
        so = Path(cls.tmp.name) / "ruido.so"
        subprocess.run(["gcc", "-O2", "-shared", "-fPIC", "-I", str(motor.CARPETA / "dsp"),
                        str(motor.CARPETA / "dsp" / "ruido.c"), "-o", str(so), "-lm"], check=True)
        cls.lib = ctypes.CDLL(str(so))
        cls.lib.ruido_auto_nivel.argtypes = [ctypes.c_int, ctypes.c_float]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def nivel(self, actual, snr):
        return self.lib.ruido_auto_nivel(actual, snr)

    @staticmethod
    def niveles(iq, *extra):
        """(SNR, reduccion aplicada) de cada informe de calidad con video."""
        return [(q[2], q[4]) for q in ayuda.informes_calidad_con(iq, *extra) if q[2] is not None]

    def test_umbrales(self):
        for actual, snr, esperado in ((0, 40, 0), (0, 29, 0), (0, 27.9, 1), (0, 20, 1), (0, 19.9, 2),
                                      (1, 31.9, 1), (1, 32, 0), (1, 20, 1), (1, 18.1, 1), (1, 17.9, 2),
                                      (2, 10, 2), (2, 21.9, 2), (2, 22, 1), (2, 31.9, 1), (2, 32, 0)):
            self.assertEqual(self.nivel(actual, snr), esperado, f"actual {actual}, {snr} dB")

    def test_la_histeresis_no_deja_oscilar_en_el_borde(self):
        for borde, actual in ((30, 0), (30, 1), (20, 1), (20, 2)):
            cambios = 0
            for snr in (borde - 1.5, borde + 1.5) * 20:      # rebota +-1.5 dB alrededor del borde
                nuevo = self.nivel(actual, snr)
                cambios += nuevo != actual
                actual = nuevo
            self.assertEqual(cambios, 0, f"borde de {borde} dB")

    def test_una_imagen_limpia_queda_en_nada(self):
        for ruido in (0.0, 0.03):
            n = self.niveles(np.tile(gen("PAL", 0.5, None, ruido), 3), "-n", "3")
            self.assertGreaterEqual(len(n), 2)
            self.assertGreaterEqual(min(s for s, _ in n), 30, "no era una senal limpia")
            self.assertEqual({r for _, r in n}, {0}, f"ruido {ruido}")

    def test_ruido_visible_da_suave_o_fuerte(self):
        for ruido, esperado in ((0.1, 1), (0.25, 2)):
            n = self.niveles(np.tile(gen("PAL", 0.5, None, ruido), 3), "-n", "3")
            print(f"\n  ruido {ruido}: SNR {n[-1][0]:.1f} dB -> nivel {n[-1][1]}")
            self.assertEqual({r for _, r in n}, {esperado}, f"ruido {ruido}")

    def test_elegido_a_mano_manda_el_pedido(self):
        iq = np.tile(gen("PAL", 0.5, None, 0.0), 2)
        for pedido in "012":
            self.assertEqual({r for _, r in self.niveles(iq, "-n", pedido)}, {int(pedido)})

    def test_cambia_de_a_poco(self):
        # limpio y despues muy ruidoso: va de Nada a Fuerte por pasos, con 2 s entre cambios
        # trozos de 0.5 s repetidos: generar 1.5 s de una vez pasa los 4 GB de RAM
        # 0.28 = 0.25 * raiz(20/16): el mismo ruido por MHz que a 16 MS/s, bien adentro de Fuerte
        iq = np.concatenate([gen("PAL", 0.5, None, 0.03)] * 3 + [gen("PAL", 0.5, None, 0.28)] * 9)
        n = [r for _, r in self.niveles(iq, "-n", "3")]
        self.assertEqual(n[0], 0)
        self.assertEqual(n[-1], 2)
        cambios = [i for i in range(1, len(n)) if n[i] != n[i - 1]]
        for a, b in zip(cambios, cambios[1:]):
            self.assertGreaterEqual(b - a, 4, f"dos cambios en menos de 2 s: {n}")
        self.assertGreaterEqual(cambios[0], 3)      # no salta apenas llega el ruido

    def test_en_una_imagen_limpia_no_cambia_nada(self):
        iq = gen("PAL", 0.5, None, 0.0)
        a, b = ayuda.cuadros(iq, "-d", "2", "-n", "0"), ayuda.cuadros(iq, "-d", "2", "-n", "3")
        self.assertEqual(len(a), len(b))
        self.assertTrue(all((x == y).all() for x, y in zip(a, b)))

    def test_en_una_imagen_ruidosa_baja_el_ruido(self):
        medir = ReduccionDeRuido.medir
        sin = medir(frames("PAL", None, CAMPO, 1.0, 0.25, "0"))
        auto = medir(frames("PAL", None, CAMPO, 1.0, 0.25, "3"))
        fuerte = medir(frames("PAL", None, CAMPO, 1.0, 0.25, "2"))
        print(f"\n  ruido 0.25: desvio nada {sin[0]:.1f}, auto {auto[0]:.1f}, fuerte {fuerte[0]:.1f}")
        self.assertLess(auto[0], 0.6 * sin[0])
        self.assertGreater(auto[1], sin[1] + 3.5)


class Desenfasis(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        motor.compilar()

    def test_no_arruina_sync_ni_color(self):
        for norma in ("PAL", "NTSC"):
            iq = gen(norma, 0.3)
            q = ayuda.informes_calidad(np.concatenate([iq] * 4))   # 1.2 s
            q2 = [motor.calidad(d) for t, d in ayuda.mensajes(np.concatenate([iq] * 4), "-e") if t == b"Q"]
            self.assertGreaterEqual(q2[-1][0], 90, norma)
            self.assertGreaterEqual(q2[-1][1], 90, norma)
            self.assertGreater(q2[-1][2], q[-1][2] - 6, norma)
            for f in ayuda.cuadros(iq, "-e")[4:]:
                for i, b in enumerate(BARRAS):
                    visto = f[60:200, i * 80 + 25:i * 80 + 55].astype(float).mean((0, 1))
                    np.testing.assert_allclose(visto, np.array(b) * 255, atol=32, err_msg=norma)

    @staticmethod
    def error_barras(fs):
        """Error rms contra las barras ideales, sin contar 6 pixeles a cada lado de los bordes."""
        ref = np.array([np.array(BARRAS[min(x // 80, 7)]) * 255 for x in range(640)])
        sirve = np.ones(640, bool)
        for b in range(1, 8):
            sirve[b * 80 - 6:b * 80 + 6] = False
        return np.sqrt(np.mean([((f[60:200].astype(float)[:, sirve] - ref[sirve]) ** 2).mean() for f in fs[5:]]))

    def test_con_una_fuente_preenfatizada_mejora(self):
        # el estante es la inversa de la preenfasis: con un VTX que preenfatiza devuelve el video
        # a su forma y baja el ruido; sin preenfasis no empeora la imagen
        for ruido in (0.0, 0.2):
            pre = senal.generar("PAL", 0.4, ruido=ruido, preenfasis=True)
            sin_e, con_e = (self.error_barras(ayuda.cuadros(pre, *e)) for e in ((), ("-e",)))
            print(f"\n  fuente preenfatizada, ruido {ruido}: error rms {sin_e:.1f} -> {con_e:.1f} con desenfasis")
            self.assertLess(con_e, sin_e)
            normal = gen("PAL", 0.4, None, ruido)
            sin_e, con_e = (self.error_barras(ayuda.cuadros(normal, *e)) for e in ((), ("-e",)))
            self.assertLess(con_e, sin_e + 2)


class AudioSubportadora(unittest.TestCase):
    TONO = 1000

    @classmethod
    def setUpClass(cls):
        motor.compilar()

    @staticmethod
    def pico(x, fs=48000):
        x = x[len(x) // 4:].astype(float)
        sp = np.abs(np.fft.rfft(x * np.hanning(len(x))))
        k = sp.argmax()
        otros = np.concatenate([sp[:max(k - 8, 0)], sp[k + 9:]])
        return np.fft.rfftfreq(len(x), 1 / fs)[k], 20 * np.log10(sp[k] / np.sqrt((otros ** 2).mean()))

    def con_audio(self, mhz, ruido=0.1, amp=15, tono=None):
        return gen("PAL", 0.6, None, ruido, (mhz * 1e6, amp, tono or self.TONO, 25e3))

    def test_recupera_el_tono_en_cada_subportadora(self):
        for mhz in (6.5, 6.0, 5.5):
            pcm, abierto = ayuda.audio_pcm(self.con_audio(mhz), "-U", str(mhz))
            hz, relacion = self.pico(pcm)
            self.assertAlmostEqual(hz, self.TONO, delta=4, msg=f"{mhz} MHz")
            self.assertGreater(relacion, 30, f"{mhz} MHz: tono a {relacion:.0f} dB sobre el resto")
            self.assertGreater(np.mean(abierto), 0.9)
            # la desviacion de 25 kHz tiene que dar 25/75 de la plena escala
            self.assertAlmostEqual(np.abs(pcm[len(pcm) // 4:]).max() / 32767, 25 / 75, delta=0.07)

    @staticmethod
    def repetida(mhz, veces, **kw):
        """Un segundo de senal con audio repetido `veces` veces (generarla entera pesa mucho)."""
        return np.tile(gen("PAL", 0.5, None, 0.1, (mhz * 1e6, 15, 1000, 25e3)), 2 * veces)

    def test_subportadora_automatica_las_encuentra_todas(self):
        # 6.5 se prueba primero; 6.0 y 5.5 despues de ~1 s sin detectar la anterior
        for mhz, veces in ((6.5, 2), (6.0, 3), (5.5, 4)):
            pcm, abierto = ayuda.audio_pcm(self.repetida(mhz, veces), "-U", "auto")
            hz, relacion = self.pico(pcm[-48000:])
            self.assertAlmostEqual(hz, 1000, delta=6, msg=f"{mhz} MHz")
            self.assertGreater(relacion, 30, f"{mhz} MHz")
            self.assertEqual(sum(abierto[-200:]), 200, f"{mhz} MHz: se perdio la subportadora")

    def test_subportadora_automatica_se_queda_donde_la_detecta(self):
        pcm, abierto = ayuda.audio_pcm(self.repetida(6.0, 4), "-U", "0")
        primera = abierto.index(1)
        self.assertTrue(all(abierto[primera:]), "una vez detectada no se mueve")
        self.assertLess(primera * 0.002, 1.6)       # a lo sumo el segundo de 6.5 y el squelch

    def test_subportadora_automatica_sin_senal_es_silencio(self):
        pcm, abierto = ayuda.audio_pcm(np.tile(gen("PAL", 0.5, None, 0.1), 6), "-U", "auto")
        self.assertGreater(len(pcm), 100000)
        self.assertEqual(int(np.abs(pcm).max()), 0)
        self.assertEqual(sum(abierto), 0)

    def test_subportadora_fija_no_busca_otra(self):
        pcm, abierto = ayuda.audio_pcm(self.repetida(6.0, 3), "-U", "6.5")
        self.assertEqual(int(np.abs(pcm).max()), 0)
        self.assertEqual(sum(abierto), 0)

    def test_otro_tono(self):
        pcm, _ = ayuda.audio_pcm(self.con_audio(6.5, tono=2500), "-U", "6.5")
        self.assertAlmostEqual(self.pico(pcm)[0], 2500, delta=5)

    def test_48_khz_y_trozos_chicos(self):
        mensajes = [d for t, d in ayuda.mensajes(self.con_audio(6.5), "-U", "6.5") if t == b"U"]
        muestras = sum((len(d) - 1) // 2 for d in mensajes)
        self.assertAlmostEqual(muestras / 0.6, 48000, delta=500)
        self.assertLessEqual(max((len(d) - 1) // 2 for d in mensajes), 100)     # ~2 ms por mensaje

    def test_sin_subportadora_es_silencio(self):
        for ruido in (0.0, 0.3):
            pcm, abierto = ayuda.audio_pcm(gen("PAL", 0.6, None, ruido), "-U", "6.5")
            self.assertGreater(len(pcm), 20000)
            self.assertEqual(int(np.abs(pcm).max()), 0, f"ruido {ruido}")
            self.assertEqual(sum(abierto), 0)

    def test_ruido_puro_es_silencio(self):
        ruido = np.random.default_rng(3).normal(0, 30, 9_600_000).astype(np.int8)
        pcm, abierto = ayuda.audio_pcm(ruido, "-U", "6.5")
        self.assertGreater(len(pcm), 10000)
        self.assertEqual(int(np.abs(pcm).max()), 0)

    def test_subportadora_equivocada_es_silencio(self):
        pcm, _ = ayuda.audio_pcm(self.con_audio(6.0), "-U", "6.5")
        self.assertEqual(int(np.abs(pcm).max()), 0)

    def test_apagado_no_manda_ni_calcula_nada(self):
        iq = self.con_audio(6.5)
        self.assertEqual(len(ayuda.audio_pcm(iq)[0]), 0)

    def test_la_subportadora_pasa_el_filtro_de_iq(self):
        # el FIR de 31 taps y 7 MHz de demod.c (misma formula que filtros.c)
        taps, m = 31, 30
        k = np.arange(taps)
        x = k - m / 2
        h = np.where(x == 0, 2 * 7e6 / 20e6, np.sin(2 * np.pi * 7e6 / 20e6 * x) / (np.pi * np.where(x == 0, 1, x)))
        h = h * (0.54 - 0.46 * np.cos(2 * np.pi * k / m))
        h /= h.sum()
        db = lambda f: 20 * np.log10(abs((h * np.exp(-2j * np.pi * f / 20e6 * k)).sum()))  # noqa
        self.assertGreater(db(5.5e6), -0.5)
        self.assertGreater(db(6.0e6), -0.5)
        self.assertGreater(db(6.5e6), -1.5)

    def test_con_un_corrimiento_de_portadora_sigue_andando(self):
        # el AFC corrige antes del filtro, asi que la subportadora no se corre
        iq = senal.generar("PAL", 1.0, ruido=0.05, desvio=1.0e6, audio=(6.5e6, 15, 1000, 25e3))
        pcm, abierto = ayuda.audio_pcm(iq, "-U", "6.5", "-A")
        self.assertAlmostEqual(self.pico(pcm[len(pcm) // 3:])[0], 1000, delta=6)

    def test_no_se_toca_el_video(self):
        iq = self.con_audio(6.5)
        a = ayuda.cuadros(iq)
        b = ayuda.cuadros(iq, "-U", "6.5")
        self.assertEqual(len(a), len(b))
        self.assertTrue(all((x == y).all() for x, y in zip(a, b)))


class Reproduccion(unittest.TestCase):
    """El reproductor, con un comando falso: nunca suena nada de verdad."""

    def test_manda_el_pcm_al_comando(self):
        with tempfile.TemporaryDirectory() as d:
            salida = Path(d) / "pcm"
            r = Reproductor(["sh", "-c", f"cat > {salida}"])
            self.assertTrue(r.iniciar())
            datos = bytes(range(200)) * 4
            for i in range(0, len(datos), 100):
                r.escribir(datos[i:i + 100])
                time.sleep(0.003)
            time.sleep(0.2)
            r.detener()
            self.assertEqual(salida.read_bytes(), datos)
            self.assertIsNone(r.proc)

    def test_si_se_atrasa_tira_lo_viejo_y_no_bloquea(self):
        r = Reproductor(["sh", "-c", "sleep 5"])
        self.assertTrue(r.iniciar())
        t0 = time.monotonic()
        for _ in range(200):
            r.escribir(b"\0" * 20000)       # mas de lo que cabe en la tuberia
        self.assertLess(time.monotonic() - t0, 0.5)
        self.assertGreater(r.descartados, 100)
        r.detener()

    def test_sin_reproductor_avisa(self):
        r = Reproductor(["no-existe-este-comando"])
        self.assertFalse(r.iniciar())
        self.assertIn("audio", r.error)
        r = Reproductor([])
        r.comando = None
        self.assertFalse(r.iniciar())

    def test_si_el_reproductor_se_cierra_lo_dice(self):
        r = Reproductor(["true"])
        r.iniciar()
        time.sleep(0.1)
        for _ in range(20):
            r.escribir(b"\0" * 5000)
            time.sleep(0.01)
        self.assertTrue(r.error)
        r.detener()

    def test_comando_por_defecto_usa_buffers_chicos(self):
        from app.nucleo import audio
        with unittest.mock.patch("shutil.which", side_effect=lambda n: "/x/" + n if n == "pw-play" else None):
            c = audio.comando_por_defecto()
        self.assertEqual(c[0], "pw-play")
        self.assertIn("--latency=30ms", c)
        with unittest.mock.patch("shutil.which", side_effect=lambda n: "/x/aplay" if n == "aplay" else None):
            c = audio.comando_por_defecto()
        self.assertEqual(c[0], "aplay")
        self.assertTrue(any(x.startswith("--buffer-time") for x in c))


def ffmpeg_con_registro(carpeta):
    """ffmpeg falso: guarda sus argumentos; el video crudo lo vuelca al archivo y la mezcla
    (la que lleva -itsoffset) copia el video de entrada a la salida."""
    ruta = Path(carpeta) / "ffmpeg"
    ruta.write_text('#!/bin/sh\necho "$@" >> "%s/llamadas.txt"\nfor a; do last="$a"; done\n'
                    'case "$*" in *itsoffset*) cp "$5" "$last";; *) cat > "$last";; esac\n' % carpeta)
    ruta.chmod(0o755)
    return carpeta


class GrabacionConAudio(unittest.TestCase):
    def grabar(self, senal_audio):
        with tempfile.TemporaryDirectory() as d:
            bin_ = Path(d) / "bin"
            bin_.mkdir()
            ffmpeg_con_registro(str(bin_))
            entorno = dict(os.environ, PATH=f"{bin_}{os.pathsep}{os.environ['PATH']}")
            with unittest.mock.patch.dict(os.environ, entorno):
                g = G.GrabadorVideo(Path(d) / "grab")
                g.iniciar("PAL", con_audio=True)
                f = np.zeros((576, 640, 3), np.uint8)
                for i in range(10):
                    g.agregar(("PAL", 640, 576, f.tobytes()))       # cuadro completo: se escala a 480
                    g.agregar_audio(senal_audio, b"\x01\x00" * 960)
                    time.sleep(0.02)
                g.detener()
                g.esperar()
                llamadas = (bin_ / "llamadas.txt").read_text().splitlines()
                return g, llamadas, list((Path(d) / "grab").iterdir())

    def test_con_subportadora_agrega_la_pista(self):
        g, llamadas, archivos = self.grabar(True)
        self.assertEqual(len(llamadas), 2, llamadas)
        self.assertIn("640x480", llamadas[0])
        self.assertIn("-c:a aac", llamadas[1])
        self.assertIn("-f s16le -ar 48000 -ac 1", llamadas[1])
        self.assertEqual([a.suffix for a in archivos], [".mp4"], "quedaron archivos temporales")
        self.assertEqual(g.audio_error, "")

    def test_sin_subportadora_queda_solo_video(self):
        g, llamadas, archivos = self.grabar(False)
        self.assertEqual(len(llamadas), 1)
        self.assertEqual([a.suffix for a in archivos], [".mp4"])

    def test_sin_pedir_audio_no_toca_nada(self):
        with tempfile.TemporaryDirectory() as d:
            bin_ = Path(d) / "bin"
            bin_.mkdir()
            ffmpeg_con_registro(str(bin_))
            with unittest.mock.patch.dict(os.environ, PATH=f"{bin_}{os.pathsep}{os.environ['PATH']}"):
                g = G.GrabadorVideo(Path(d) / "grab")
                g.iniciar("PAL")
                g.agregar_audio(True, b"\0\0" * 100)
                g.agregar(("PAL", 640, 288, bytes(640 * 288 * 3)))
                g.detener()
                g.esperar()
                self.assertEqual(g.audio_bytes, 0)
                self.assertEqual(len((bin_ / "llamadas.txt").read_text().splitlines()), 1)


class AjustesViejos(unittest.TestCase):
    """La imagen, el ruido, el audio y el color ya no se eligen: sus ajustes viejos no cuentan."""

    def test_ya_no_hay_ajustes_de_imagen_ni_audio(self):
        for clave in ("deint", "ruido", "deenfasis", "audio", "subportadora", "color"):
            self.assertNotIn(clave, ajustes.POR_DEFECTO)

    def test_un_archivo_viejo_carga_sin_problemas(self):
        with tempfile.TemporaryDirectory() as d:
            a = Path(d) / "a.json"
            a.write_text('{"deint": "Bob", "ruido": "Fuerte", "audio": true, "subportadora": "5.5",'
                         ' "deenfasis": true, "color": false, "freq": 5800, "espectro": false, "afc": false}')
            c = ajustes.cargar(a)
            self.assertEqual(c, dict(ajustes.POR_DEFECTO, freq=5800))


class SinVentana(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        motor.compilar()
        cls.dir = tempfile.TemporaryDirectory()
        np.tile(gen("PAL", 0.5, senal.escena_movil, 0.05, (6.5e6, 15, 1000, 25e3)), 3).tofile(Path(cls.dir.name) / "a.bin")

    @classmethod
    def tearDownClass(cls):
        cls.dir.cleanup()

    def visor(self, *args):
        return subprocess.run([sys.executable, VISOR, "--sin-ajustes", "--archivo",
                               str(Path(self.dir.name) / "a.bin"), *args],
                              capture_output=True, text=True, timeout=60)

    def test_fotos_respeta_el_modo_y_siempre_sale_4_3(self):
        from PIL import Image
        for modo, extra in (("por defecto", []), ("campo", ["--deint", "campo", "--ruido", "nada"]),
                            ("bob", ["--deint", "bob"]),
                            ("cuadro", ["--deint", "cuadro", "--ruido", "fuerte", "--deenfasis"])):
            with tempfile.TemporaryDirectory() as out:
                r = self.visor("--sin-ventana", "fotos", "-n", "3", "--salida", out, *extra)
                self.assertEqual(r.returncode, 0, r.stderr)
                png = sorted(Path(out).glob("*.png"))
                self.assertEqual(len(png), 3, modo)
                with Image.open(png[0]) as im:
                    self.assertEqual(im.size, (960, 720))

    def test_audio_guarda_un_wav(self):
        with tempfile.TemporaryDirectory() as d:
            destino = Path(d) / "x.wav"
            r = self.visor("--sin-ventana", "audio", "-n", "1", "--salida", str(destino))
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("x.wav", r.stdout)
            with wave.open(str(destino)) as w:
                self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate()), (1, 2, 48000))
                x = np.frombuffer(w.readframes(w.getnframes()), "<i2")
            self.assertGreater(len(x), 20000)
            self.assertAlmostEqual(AudioSubportadora.pico(x)[0], 1000, delta=8)

    def test_audio_en_una_carpeta_lo_nombra_solo(self):
        with tempfile.TemporaryDirectory() as d:
            r = self.visor("--sin-ventana", "audio", "-n", "0.5", "--salida", d)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertEqual(len(list(Path(d).glob("fpv_*.wav"))), 1)

    def test_costo_del_motor_por_campo(self):
        iq = np.tile(gen("PAL", 0.5, senal.escena_movil, 0.0), 2)
        with tempfile.NamedTemporaryFile() as f:
            iq.tofile(f.name)

            def etapa(*opc):
                tiempos = []
                for _ in range(3):
                    e = subprocess.run([str(motor.BINARIO), "-a", f.name, "-r", "-T", *opc],
                                       capture_output=True).stderr.decode()
                    tiempos.append(float(re.search(r"cuadro ([\d.]+)\)", e).group(1)))
                return min(tiempos)
            self.assertEqual(etapa(), 0.0)                  # por defecto no se hace nada extra
            self.assertLess(etapa("-d", "1"), 1.5)
            self.assertLess(etapa("-d", "2"), 2.5)
            self.assertLess(etapa("-d", "2", "-n", "2"), 3.5)


@unittest.skipUnless(shutil.which("xvfb-run"), "hace falta xvfb-run")
class Interfaz(unittest.TestCase):
    def test_controles_teclas_y_tamano_minimo(self):
        with tempfile.TemporaryDirectory() as d:
            np.tile(gen("PAL", 0.5, None, 0.0, (6.5e6, 15, 1000, 25e3)), 2).tofile(Path(d) / "a.bin")
            codigo = f"""
import sys, time
sys.path.insert(0, {str(ayuda.RAIZ)!r})
from unittest import mock
from app.nucleo import ajustes
from app.nucleo.motor import Motor
from app.ui.ventana import Ventana
cfg = ajustes.POR_DEFECTO.copy()
m = Motor(["-f", "5732", "-a", {str(Path(d) / "a.bin")!r}, "-d", "2", "-n", "3"])
ordenes = []
o = m.orden
m.orden = lambda *a: (ordenes.append(" ".join(map(str, a))), o(*a))
with mock.patch("app.nucleo.audio.comando_por_defecto", lambda: ["sh", "-c", "cat > /dev/null"]):
    v = Ventana(m, cfg, guardar=False)      # nunca suena nada de verdad
def tecla(k):
    v.tk.event_generate("<Key>", keysym=k); v.tk.update()
def paso():
    v.tk.update()
    ancho, alto = v.tk.winfo_width(), v.tk.winfo_height()
    assert alto >= 680, alto
    ultimo = v.boton_video
    abajo = ultimo.winfo_rooty() + ultimo.winfo_height() - v.tk.winfo_rooty()
    assert abajo <= alto, ("el panel no entra", abajo, alto)
    # no quedan controles de imagen, ruido, audio ni color
    for nombre in ("selector_deint", "selector_ruido", "selector_sub", "interruptor_audio",
                   "interruptor_deen", "interruptor_color"):
        assert not hasattr(v, nombre), nombre
    # el audio esta siempre prendido y busca la subportadora solo
    assert "audio 1" in ordenes and "subportadora auto" in ordenes, ordenes
    assert v.reproductor.activo
    antes = len(ordenes)
    for k in "cdnm":                    # teclas que ya no hacen nada
        tecla(k)
    assert len(ordenes) == antes, ordenes[antes:]
    t0 = time.time()
    while m.audios < 20 and time.time() - t0 < 6: v.tk.update(); time.sleep(0.01)
    assert m.audios >= 20 and m.audio_senal, m.audios
    assert v.tk.title() == "FPV Viewer", v.tk.title()
    assert v.panel_espectro.winfo_height() >= 170, v.panel_espectro.winfo_height()
    print("ok")
    v.tk.destroy()
v.tk.after(1500, paso)
v.correr(); m.cerrar()
"""
            r = subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 1600x900x24", sys.executable, "-c", codigo],
                               capture_output=True, text=True, timeout=90)
            self.assertIn("ok", r.stdout, r.stderr[-2000:])


if __name__ == "__main__":
    import unittest.mock  # noqa: F401
    unittest.main()
