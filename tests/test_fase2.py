#!/usr/bin/env python3
"""Pruebas de espectro, escaner de banda y AFC con senal sintetica (sin radio):
python3 tests/test_fase2.py"""
import ctypes
import functools
import io
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.nucleo import ajustes, banda as banda_viva, canales, escaner, motor  # noqa: E402
from tests import ayuda  # noqa: E402
from tests.senal import BARRAS, banda, generar  # noqa: E402

VISOR = str(ayuda.RAIZ / "visor.py")


@functools.lru_cache(maxsize=None)
def pal(desvio=0.0, repeticiones=10):
    """0.2 s de PAL (5 cuadros justos) repetido: dura 2 s con un corte cada 0.2 s."""
    return np.tile(generar("PAL", 0.2, 0.0, desvio), repeticiones)


def espectros(iq, *extra):
    """Mensajes 'S' del motor al reproducir iq sin esperas: [(modo, centro, indice, total, dB)]."""
    return [motor.espectro(d) for t, d in ayuda.mensajes(iq, "-S", *extra) if t == b"S"]


def error_de_color(mensaje_video):
    nombre, ancho, alto, rgb = mensaje_video
    img = np.frombuffer(rgb, np.uint8).reshape(alto, ancho, 3).astype(float)
    return max(np.abs(img[60:200, i * 80 + 25:i * 80 + 55].mean((0, 1)) - np.array(b) * 255).max()
               for i, b in enumerate(BARRAS))


class Fft(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        motor.compilar()
        cls.tmp = tempfile.TemporaryDirectory()
        so = Path(cls.tmp.name) / "espectro.so"
        subprocess.run(["gcc", "-O3", "-ffast-math", "-shared", "-fPIC", "-I", str(motor.CARPETA / "dsp"),
                        str(motor.CARPETA / "dsp" / "espectro.c"), "-o", str(so), "-lm"], check=True)
        cls.lib = ctypes.CDLL(str(so))

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def fft_c(self, x):
        re = np.ascontiguousarray(x.real, dtype=np.float32)
        im = np.ascontiguousarray(x.imag, dtype=np.float32)
        p = ctypes.POINTER(ctypes.c_float)
        self.lib.espectro_fft(re.ctypes.data_as(p), im.ctypes.data_as(p))
        return re + 1j * im

    def test_fft_igual_a_numpy(self):
        rng = np.random.default_rng(5)
        for _ in range(5):
            x = rng.normal(size=1024) + 1j * rng.normal(size=1024)
            esperado = np.fft.fft(x)
            np.testing.assert_allclose(self.fft_c(x), esperado, atol=2e-4 * np.abs(esperado).max())

    def test_fft_casos_simples(self):
        impulso = np.zeros(1024, complex)
        impulso[0] = 1
        np.testing.assert_allclose(self.fft_c(impulso), np.ones(1024), atol=1e-6)
        tono = np.exp(2j * np.pi * 100 * np.arange(1024) / 1024)
        y = np.abs(self.fft_c(tono))
        self.assertEqual(int(y.argmax()), 100)
        self.assertAlmostEqual(float(y[100]), 1024, delta=0.05)
        self.assertLess(float(np.delete(y, 100).max()), 0.05)


class Espectro(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        motor.compilar()

    def test_tono_en_su_bin_y_con_su_nivel(self):
        n = int(0.3 * 20e6)
        t = np.arange(n)
        rng = np.random.default_rng(1)
        z = 100 * np.exp(2j * np.pi * 3.125e6 * t / 20e6) + rng.normal(0, 3, n) + 1j * rng.normal(0, 3, n)
        iq = np.empty(2 * n, np.int8)
        iq[::2], iq[1::2] = np.round(z.real), np.round(z.imag)
        mensajes = espectros(iq)
        self.assertGreaterEqual(len(mensajes), 4)      # ~17 por segundo de senal
        modo, centro, indice, total, db = mensajes[2]
        self.assertEqual((modo, centro, indice, total, len(db)), (0, 5658.0, 0, 0, 1024))
        self.assertEqual(int(np.argmax(db)), 512 + 160)            # +3.125 MHz / 19.53125 kHz
        self.assertAlmostEqual(db[672], 20 * np.log10(100 / 128), delta=0.3)
        esperado = ayuda.espectro_numpy(iq[:2 * 1024 * 300])      # el mismo calculo con numpy
        self.assertAlmostEqual(float(np.median(db)), float(np.median(esperado)), delta=1.0)

    def test_sin_pedirlo_no_se_manda_espectro(self):
        self.assertEqual([t for t, _ in ayuda.mensajes(pal()) if t == b"S"], [])

    def test_frecuencia_en_el_mensaje_y_sin_continua(self):
        iq = banda(5800, [], 0.3, ruido=2, continua=40)     # solo ruido y la espiga de continua
        mensajes = espectros(iq, "-f", "5800")
        db = np.array(mensajes[1][4])
        self.assertEqual(mensajes[1][1], 5800.0)
        # la espiga (amplitud 40) se le saca antes de la ventana: queda a nivel de ruido
        self.assertLess(db[512] - np.median(db), 6)

    def test_el_costo_es_bajo(self):
        iq = pal()
        t = []
        for extra in ((), ("-S",)):
            mejor = 9
            for _ in range(3):
                with tempfile.NamedTemporaryFile() as f:
                    iq.tofile(f.name)
                    t0 = time.process_time()
                    subprocess.run([str(motor.BINARIO), "-a", f.name, "-r", *extra],
                                   stdout=subprocess.DEVNULL, check=True)
                    mejor = min(mejor, time.process_time() - t0)
            t.append(mejor)
        self.assertLess(t[1], t[0] * 1.15 + 0.03, f"sin espectro {t[0]:.2f} s, con espectro {t[1]:.2f} s")


class DeteccionDePicos(unittest.TestCase):
    """escaner.detectar sobre perfiles armados con numpy (sin motor)."""
    CARRIERAS = [(5658, "video", 60), (5732, "video", 25), (5800, "cw", 50), (5880, "video", 12),
                 (5917, "video", 40), (5765.5, "video", 30), (5690, "cw", 8), (5840, "cw", 100)]

    @classmethod
    def setUpClass(cls):
        cls.saltos = ayuda.saltos_numpy(cls.CARRIERAS, ruido=1.5, continua=30)
        cls.perfil, cls.senales = escaner.analizar(cls.saltos)

    def test_encuentra_los_videos_y_no_las_rayas(self):
        halladas = sorted(s.mhz for s in self.senales)
        esperadas = sorted(f for f, tipo, _ in self.CARRIERAS if tipo == "video")
        self.assertEqual(len(halladas), len(esperadas), halladas)
        for h, e in zip(halladas, esperadas):
            self.assertAlmostEqual(h, e, delta=0.8)
        for s in self.senales:                  # ni la espiga de continua de cada salto ni las rayas
            for raya in (5800, 5690, 5840):
                self.assertGreater(abs(s.mhz - raya), 8)
            self.assertGreaterEqual(s.ancho, escaner.MIN_ANCHO_MHZ)

    def test_fuerza_y_nombre_del_canal(self):
        por_freq = {round(s.mhz): s for s in self.senales}
        fuerte = por_freq[min(por_freq, key=lambda f: abs(f - 5658))]
        debil = por_freq[min(por_freq, key=lambda f: abs(f - 5880))]
        self.assertEqual(fuerte.canal, "R1")
        self.assertEqual(debil.canal, "R7")
        self.assertGreater(fuerte.db, debil.db + 8)
        self.assertEqual(self.senales[0].canal, "R1")       # ordenadas de mas a menos fuerte
        self.assertGreater(debil.db, 8)

    def test_las_del_borde_de_la_banda(self):
        saltos = ayuda.saltos_numpy([(5622, "video", 50), (5958, "video", 50)], ruido=1.5)
        _, senales = escaner.analizar(saltos)
        self.assertEqual(len(senales), 2, senales)
        for s, esperado in zip(sorted(senales, key=lambda s: s.mhz), (5622, 5958)):
            self.assertAlmostEqual(s.mhz, esperado, delta=2.5)

    def test_solo_ruido_no_da_nada(self):
        _, senales = escaner.analizar(ayuda.saltos_numpy([], ruido=2, continua=40))
        self.assertEqual(senales, [])

    def test_perfil_sintetico_directo(self):
        # joroba de 12 MHz (video), raya de 0.06 MHz (CW) y rampa suave de 40 MHz (no es video)
        f0, paso, n = 5600.0, 0.0625, 4800
        f = f0 + np.arange(n) * paso
        p = np.full(n, 1e-6)
        p += 1e-1 * np.exp(-0.5 * ((f - 5700) / 2.5) ** 2)
        p[int((5750 - f0) / paso)] += 1e2
        db = 10 * np.log10(p * np.random.default_rng(3).gamma(60, 1 / 60, n))
        senales = escaner.detectar(f0, list(db), paso)
        self.assertEqual(len(senales), 1, senales)
        self.assertAlmostEqual(senales[0].mhz, 5700 + escaner.CENTRO_MHZ, delta=0.5)

    def test_armar_perfil_une_los_saltos_y_tapa_el_centro(self):
        # un solo piso plano a -60 dB con la espiga de continua (+30 dB) en cada centro
        saltos = []
        for c in (5626, 5638, 5650):
            db = np.full(1024, -60.0)
            db[510:515] = -30
            saltos.append((c, list(db)))
        f0, db = escaner.armar_perfil(saltos)
        self.assertAlmostEqual(f0, 5626 - 10 + 1.5 * 20 / 1024, places=3)
        self.assertLess(max(db), -55)               # la espiga no pasa al perfil
        self.assertAlmostEqual(len(db) * escaner.PASO_MHZ, 24 + 20, delta=0.1)   # de -10 a +10 MHz de cada extremo

    def test_nombre_de_canal_cercano(self):
        self.assertEqual(canales.canal_cercano(5659.5), "R1")
        self.assertEqual(canales.canal_cercano(5676), "")        # a mas de 3 MHz de todo
        self.assertEqual(canales.canal_cercano(5806.9), "R5")


class EscanerEnElMotor(unittest.TestCase):
    """Los saltos, con el archivo reproduciendose a velocidad real (en un archivo no se resintoniza,
    pero la secuencia es la misma)."""

    @classmethod
    def setUpClass(cls):
        motor.compilar()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        pal().tofile(cls.dir / "pal.bin")
        np.random.default_rng(4).normal(0, 20, 6_400_000).astype(np.int8).tofile(cls.dir / "ruido.bin")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def correr(self, archivo, ordenes, segundos=3.0, extra=()):
        """Arranca el motor en tiempo real, manda las ordenes [(t, texto)] y junta los mensajes."""
        p = subprocess.Popen([str(motor.BINARIO), "-a", str(self.dir / archivo), *extra],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        mensajes = []
        lector = threading.Thread(target=lambda: mensajes.extend(
            (time.monotonic(), t, d) for t, d in motor.leer_mensajes(p.stdout)))
        lector.start()
        t0 = time.monotonic()
        for t, texto in ordenes:
            time.sleep(max(0, t0 + t - time.monotonic()))
            p.stdin.write(texto.encode() + b"\n")
            p.stdin.flush()
        time.sleep(max(0, t0 + segundos - time.monotonic()))
        p.stdin.write(b"salir\n")
        p.stdin.close()
        p.wait(timeout=10)
        lector.join()
        p.stdout.close()
        return mensajes

    def saltos(self, mensajes):
        return [(t, motor.espectro(d)) for t, tipo, d in mensajes if tipo == b"S"]

    def test_el_medidor_manda_el_espectro_del_canal_que_mide(self):
        m = self.correr("pal.bin", [(0.2, "canales 5695 5732")], segundos=1.5)
        canal = [e for _, e in self.saltos(m) if e[0] == 3]
        self.assertGreaterEqual(len(canal), 1)
        modo, centro, indice, total, bins = canal[0]
        self.assertEqual((centro, indice, total, len(bins)), (5695.0, 0, 0, 1024))
        self.assertTrue(all(np.isfinite(b) and b > -150 for b in bins))
        self.assertGreater(len([1 for _, tipo, _ in m if tipo == b"V"]), 10, "sigue el video")

    def test_escanea_toda_la_banda_y_avisa_el_final(self):
        m = self.correr("pal.bin", [(1.0, "escanear")])
        s = [(t, e) for t, e in self.saltos(m) if e[0] != 0]
        saltos = [e for _, e in s if e[0] == 1]
        self.assertEqual(len(saltos), 29)           # (5960 - 5620) / 12 redondeado hacia arriba
        self.assertEqual([e[2] for e in saltos], list(range(29)))
        self.assertEqual(saltos[0][1], 5626.0)
        self.assertEqual(saltos[-1][1], 5962.0)
        self.assertTrue(all(e[3] == 29 and len(e[4]) == 1024 for e in saltos))
        fin = [e for _, e in s if e[0] == 2]
        self.assertEqual(len(fin), 1)
        self.assertEqual((fin[0][2], fin[0][3], len(fin[0][4])), (29, 29, 0))
        self.assertLess(s[-1][0] - s[0][0], 1.5, "el escaneo tiene que ser corto")
        # despues del escaneo vuelve el video
        despues = [t for t, tipo, _ in m if tipo == b"V" and t > s[-1][0] + 0.5]
        self.assertGreater(len(despues), 10)

    def test_escaneo_con_parametros_propios(self):
        m = self.correr("pal.bin", [(1.0, "escanear 5700 5800 20")], 2.5)
        saltos = [e for _, e in self.saltos(m) if e[0] == 1]
        self.assertEqual([e[1] for e in saltos], [5710, 5730, 5750, 5770, 5790])

    def test_auto_no_escanea_con_video(self):
        m = self.correr("pal.bin", [(1.0, "escanear auto")], 2.0)
        modos = [e[0] for _, e in self.saltos(m)]
        self.assertEqual(modos, [2])                # solo el aviso de que no hizo nada
        self.assertEqual(self.saltos(m)[0][1][3], 0)

    def test_auto_si_escanea_sin_video(self):
        m = self.correr("ruido.bin", [(1.0, "escanear auto")], 2.5)
        modos = [e[0] for _, e in self.saltos(m)]
        self.assertEqual(modos.count(1), 29)

    def test_sintonizar_corta_el_escaneo(self):
        m = self.correr("pal.bin", [(1.0, "escanear"), (1.12, "frec 5732")], 2.5)
        e = self.saltos(m)
        fin = [x for _, x in e if x[0] == 2]
        self.assertEqual(len(fin), 1)
        self.assertLess(fin[0][2], fin[0][3])       # se hicieron menos saltos de los que eran
        self.assertLess(len([x for _, x in e if x[0] == 1]), 29)

    def test_no_escanea_mientras_graba_iq(self):
        m = self.correr("pal.bin", [(0.5, "grabar_iq " + str(self.dir / "x.sigmf-data")),
                                    (1.5, "escanear")], 2.5)
        self.assertEqual([x[0] for _, x in self.saltos(m)], [2])
        self.assertEqual(self.saltos(m)[0][1][3], 0)


class BandaEnVivo(unittest.TestCase):
    """La banda compuesta con lo ultimo medido en cada frecuencia (python puro, sin senales)."""

    @staticmethod
    def espectro(ruido=-65.0, joroba=0.0):
        """1024 bins: ruido plano y, si se pide, una joroba de ~10 MHz en el centro."""
        return [ruido + (joroba if abs(i - 512) < 320 else 0.0) for i in range(1024)]

    def test_lo_nunca_medido_queda_de_fondo(self):
        b = banda_viva.BandaViva()
        self.assertIsNone(b.fila(0.0))
        b.poner_salto(5700.0, self.espectro(), 0.0)
        valores, piso = b.fila(0.0)
        medidos = [i for i, v in enumerate(valores) if v > -1e9]
        self.assertGreater(len(medidos), 150)
        self.assertLess(len(medidos), 250)          # solo +-6.5 MHz del salto, no toda la banda
        i = int(round((5700 - banda_viva.DESDE) / escaner.PASO_MHZ))
        self.assertTrue(medidos[0] < i < medidos[-1])
        self.assertEqual(valores[0], -float("inf"))
        self.assertAlmostEqual(piso, -65.0, delta=0.5)

    def test_lo_mas_nuevo_pisa_a_lo_viejo_en_su_zona(self):
        b = banda_viva.BandaViva()
        b.poner_salto(5700.0, self.espectro(), 0.0)
        b.poner_salto(5800.0, self.espectro(), 0.0)
        b.poner_salto(5700.0, self.espectro(joroba=30), 5.0)
        valores, _ = b.fila(5.0)
        i700 = int(round((5700 - banda_viva.DESDE) / escaner.PASO_MHZ))
        i800 = int(round((5800 - banda_viva.DESDE) / escaner.PASO_MHZ))
        self.assertGreater(valores[i700], -45)
        self.assertLess(valores[i800], -60)

    def test_los_escaneos_entran_en_la_misma_banda(self):
        b = banda_viva.BandaViva()
        saltos = [(c, self.espectro(joroba=25)) for c in (5700.0, 5712.0, 5724.0)]
        f0, db = escaner.armar_perfil(saltos)
        b.poner_perfil(f0, db, 1.0)
        valores, _ = b.fila(1.0)
        i = int(round((5712 - banda_viva.DESDE) / escaner.PASO_MHZ))
        self.assertGreater(valores[i], -45)
        self.assertEqual(valores[int(round((5800 - banda_viva.DESDE) / escaner.PASO_MHZ))], -float("inf"))

    def test_lo_viejo_se_apaga_un_poco_pero_no_el_ruido(self):
        b = banda_viva.BandaViva()
        b.poner_salto(5700.0, self.espectro(joroba=30), 0.0)
        b.poner_salto(5800.0, self.espectro(), 0.0)
        nuevo, piso = b.fila(0.0)
        viejo, _ = b.fila(banda_viva.OLVIDO_S)
        i = int(round((5700 - banda_viva.DESDE) / escaner.PASO_MHZ))
        self.assertAlmostEqual(viejo[i] - piso, (nuevo[i] - piso) * banda_viva.OLVIDO_MIN, delta=1.0)
        self.assertGreater(viejo[i] - piso, 10)         # sigue a la vista
        j = int(round((5800 - banda_viva.DESDE) / escaner.PASO_MHZ))
        self.assertAlmostEqual(viejo[j], nuevo[j], delta=0.5)

    def test_el_piso_sale_del_ruido_aunque_haya_portadoras(self):
        b = banda_viva.BandaViva()
        for c in (5658.0, 5695.0, 5732.0):
            b.poner_salto(c, self.espectro(joroba=30), 0.0)
        b.poner_salto(5800.0, self.espectro(), 0.0)
        b.poner_salto(5900.0, self.espectro(), 0.0)
        _, piso = b.fila(0.0)
        self.assertAlmostEqual(piso, -65.0, delta=1.0)


class Normalizacion(unittest.TestCase):
    def test_el_ruido_queda_oscuro_y_la_portadora_brillante(self):
        piso = -65.0
        n = banda_viva.niveles([piso, piso + 1, piso + 25, piso + 35, piso + 80, -float("inf")], piso)
        self.assertLess(n[0], 40)
        self.assertLess(n[1], 50)
        self.assertGreater(n[2], 170)           # 25 dB sobre el ruido: bien visible
        self.assertGreater(n[3], 230)           # el tope de la escala esta a ~35 dB
        self.assertEqual(n[4], 255)
        self.assertEqual(n[5], 0)               # lo no medido es fondo

    def test_sigue_al_piso(self):
        self.assertEqual(banda_viva.niveles([-40.0], -40.0), banda_viva.niveles([-65.0], -65.0))

    def test_percentil(self):
        self.assertEqual(banda_viva.percentil(list(range(100)), 0.1), 10)
        self.assertIsNone(banda_viva.percentil([], 0.1))


class Afc(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        motor.compilar()

    def correr(self, iq, *extra):
        mensajes = ayuda.mensajes(iq, *extra)
        cuadros = [motor.video(d) for t, d in mensajes if t == b"V"]
        afc = [motor.afc(d) for t, d in mensajes if t == b"A"]
        return cuadros, afc

    def test_corrimientos_se_miden_y_se_corrigen(self):
        for desvio in (700e3, -1.2e6, 1.8e6):
            cuadros, afc = self.correr(pal(desvio), "-A")
            self.assertTrue(afc[-1][0])
            self.assertAlmostEqual(afc[-1][1] / 1e3, desvio / 1e3, delta=30, msg=f"{desvio}")
            self.assertGreater(len(cuadros), 90)
            ultimos = [error_de_color(c) for c in cuadros[-30:]]
            self.assertLess(max(ultimos), 15, f"colores a {desvio / 1e3:.0f} kHz")

    def test_sin_afc_un_corrimiento_grande_arruina_la_imagen(self):
        cuadros, afc = self.correr(pal(-1.2e6))
        self.assertEqual(afc[-1], (False, 0.0))
        sin = np.mean([error_de_color(c) for c in cuadros[-30:]])
        con = np.mean([error_de_color(c) for c in self.correr(pal(-1.2e6), "-A")[0][-30:]])
        self.assertGreater(sin, 40)
        self.assertLess(con, 15)

    def test_centrada_no_se_mueve(self):
        cuadros, afc = self.correr(pal(0.0), "-A")
        self.assertLess(abs(afc[-1][1]), 20e3)
        self.assertLess(error_de_color(cuadros[-1]), 15)

    def test_con_ruido(self):
        iq = np.tile(generar("PAL", 0.2, 0.15, 700e3), 10)
        cuadros, afc = self.correr(iq, "-A")
        self.assertAlmostEqual(afc[-1][1] / 1e3, 700, delta=60)

    def test_tope(self):
        _, afc = self.correr(pal(3.0e6), "-A")
        self.assertEqual(afc[-1][1], 2.0e6)                # no pasa de +-2 MHz

    def test_ntsc(self):
        iq = np.tile(generar("NTSC", 0.2, 0.0, -900e3), 10)
        _, afc = self.correr(iq, "-A")
        self.assertAlmostEqual(afc[-1][1] / 1e3, -900, delta=30)

    def test_apagar_y_sintonizar_la_reinician(self):
        with tempfile.TemporaryDirectory() as d:
            pal(-1.2e6, 12).tofile(Path(d) / "x.bin")
            m = motor.Motor(["-a", str(Path(d) / "x.bin"), "-A"])
            try:
                time.sleep(1.6)
                self.assertAlmostEqual(m.afc[1] / 1e3, -1200, delta=40)
                m.orden("frec", 5658)                      # sintonizar a mano: vuelve a cero
                time.sleep(0.1)
                m.afc = (True, 99.0)
                time.sleep(0.9)                            # y de ahi vuelve a engancharse
                self.assertAlmostEqual(m.afc[1] / 1e3, -1200, delta=60)
                m.orden("afc", 0)
                time.sleep(0.8)
                self.assertEqual(m.afc, (False, 0.0))
            finally:
                m.cerrar()


class SinVentanaYAjustes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        motor.compilar()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        pal(-1.2e6).tofile(cls.dir / "pal.bin")
        np.random.default_rng(4).normal(0, 20, 6_400_000).astype(np.int8).tofile(cls.dir / "ruido.bin")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def visor(self, archivo, *args):
        return subprocess.run([sys.executable, VISOR, "--sin-ajustes", "--archivo",
                               str(self.dir / archivo), *args], capture_output=True, text=True, timeout=90)

    def test_escanear_sin_ventana(self):
        r = self.visor("ruido.bin", "--sin-ventana", "escanear")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("No video signal found", r.stdout)

    def test_escanear_lista_con_encabezado(self):
        r = self.visor("pal.bin", "--sin-ventana", "escanear")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("#"))
        self.assertIn("Channel", r.stdout.splitlines()[0])

    def test_calidad_muestra_el_afc(self):
        r = self.visor("pal.bin", "--sin-ventana", "calidad", "-n", "2.5")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("AFC", r.stdout.splitlines()[0])
        self.assertRegex(r.stdout.splitlines()[-1], r"-1[12]\d\d\s*$")     # ~ -1200 kHz
        r = self.visor("pal.bin", "--sin-ventana", "calidad", "-n", "1.5", "--sin-afc")
        self.assertTrue(r.stdout.splitlines()[-1].rstrip().endswith("off"))

    def test_ajustes_nuevos(self):
        for clave in ("afc", "espectro"):           # el AFC y la cascada son automaticos
            self.assertNotIn(clave, ajustes.POR_DEFECTO)
        with tempfile.TemporaryDirectory() as d:
            a = Path(d) / "a.json"
            a.write_text('{"afc": false, "espectro": false, "freq": 5800}')     # archivo viejo
            self.assertEqual(ajustes.cargar(a), dict(ajustes.POR_DEFECTO, freq=5800))
            ajustes.guardar(dict(ajustes.POR_DEFECTO, afc=False), a)
            self.assertNotIn("afc", a.read_text())


@unittest.skipUnless(shutil.which("xvfb-run"), "hace falta xvfb-run")
class Interfaz(unittest.TestCase):
    """La ventana, en un X virtual (nunca en la pantalla real)."""

    def test_banda_viva_con_video_marca_el_canal_y_avanza_sola(self):
        codigo = f"""
import sys, tkinter as tk
sys.path.insert(0, {str(ayuda.RAIZ)!r})
from app.ui import tema
from app.ui.espectro import PanelEspectro
raiz = tk.Tk(); raiz.geometry("900x300"); tema.cargar_fuentes()
p = PanelEspectro(raiz, lambda mhz: None); p.pack(fill="both", expand=True)
raiz.update()
p.poner_sintonizado(5658, "R"); p.poner_modo("banda")
bins = [-65.0 + (30 if abs(i - 512) < 300 else 0) for i in range(1024)]
p.mostrar_vivo(5658.0, bins)
p.poner_canal(5732.0, bins)
p.poner_video(True)
p.avanzar(100.0); p.avanzar(100.1); p.avanzar(100.3)     # la segunda no toca: faltan 0.25 s
raiz.update()
assert p.historia.imagen.getpixel((p._x(5658) - 46, 0)) > 100, "la portadora tiene que verse"
assert p.historia.imagen.getpixel((p._x(5800) - 46, 0)) == 0, "lo no medido es fondo"
assert p.historia.imagen.getpixel((p._x(5658) - 46, 5)) == 0, "dos filas de 2 px, la tercera no existe"
assert p.find_withtag("senales"), "con video se marca el canal sintonizado"
assert p._marcas == [], "el sintonizado no se elige con click"
p.poner_video(False)
assert not p.find_withtag("senales")
print("ok")
"""
        r = subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 1600x900x24", sys.executable, "-c", codigo],
                           capture_output=True, text=True, timeout=60)
        self.assertIn("ok", r.stdout, r.stderr[-1500:])

    def test_escaneo_desde_la_ventana(self):
        with tempfile.TemporaryDirectory() as d:
            pal().tofile(Path(d) / "pal.bin")
            codigo = f"""
import sys, time
sys.path.insert(0, {str(ayuda.RAIZ)!r})
from app.nucleo import ajustes
from app.nucleo.motor import Motor
from unittest import mock
from app.ui.ventana import Ventana
cfg = ajustes.POR_DEFECTO.copy()
m = Motor(["-f", "5732", "-a", {str(Path(d) / "pal.bin")!r}])
with mock.patch("app.nucleo.audio.comando_por_defecto", lambda: ["sh", "-c", "cat > /dev/null"]):
    v = Ventana(m, cfg, guardar=False)      # el audio no suena de verdad
ordenes = []
o = m.orden
m.orden = lambda *a: (ordenes.append(" ".join(map(str, a))), o(*a))
log = []
def paso():
    v.tk.update()
    assert v.panel_espectro.winfo_ismapped()            # la cascada siempre esta
    assert m.espectros > 5, m.espectros                 # llegan espectros en vivo
    antes = len(ordenes)
    for k in "epa":                                     # ya no hay escanear manual, cascada ni AFC
        v.tk.event_generate("<Key>", keysym=k); v.tk.update()
    assert len(ordenes) == antes and not v.escaneando and v.panel_espectro.winfo_ismapped()
    assert not hasattr(v, "interruptor_afc") and not hasattr(v, "interruptor_espectro")
    v._escanear()                                       # lo mismo que hace solo cuando no hay video
    assert v.escaneando and "escanear" in ordenes
    t0 = time.time()
    while v.escaneando and time.time() - t0 < 8:
        v.tk.update(); time.sleep(0.01)
    assert not v.escaneando, "el escaneo no termino"
    assert v.panel_espectro.perfil and v.panel_espectro.modo == "vivo"   # no cambia de vista solo
    v._tocar_senal(5800.4)                              # elegir una senal marcada
    assert v.mhz == 5800 and "frec 5800" in ordenes, (v.mhz, ordenes)
    print("ok")
    v.tk.destroy()
v.tk.after(1500, paso)
v.correr(); m.cerrar()
"""
            r = subprocess.run(["xvfb-run", "-a", "-s", "-screen 0 1600x900x24", sys.executable, "-c", codigo],
                               capture_output=True, text=True, timeout=90)
            self.assertIn("ok", r.stdout, r.stderr[-1500:])


if __name__ == "__main__":
    unittest.main()
