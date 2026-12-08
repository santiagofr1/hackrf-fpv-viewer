#!/usr/bin/env python3
"""Pruebas de calidad, grabacion de IQ y video, ajustes y modo sin ventana (sin radio):
python3 tests/test_fase1.py"""
import functools
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.nucleo import ajustes, motor  # noqa: E402
from app.grabacion import sigmf  # noqa: E402
from app.grabacion import mp4 as G  # noqa: E402
from tests import ayuda  # noqa: E402
from tests.senal import generar  # noqa: E402

VISOR = str(ayuda.RAIZ / "visor.py")


@functools.lru_cache(maxsize=None)
def senal(norma, segundos=1.2, con_ruido=0.0):
    """Senal sintetica; se guarda porque generarla es lo que mas tarda."""
    return generar(norma, segundos, con_ruido)


def ruido(sigma, segundos=1.2, semilla=2):
    return np.random.default_rng(semilla).normal(0, sigma, int(segundos * 40e6)).astype(np.int8)


class Calidad(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        motor.compilar()

    def test_senal_limpia_engancha(self):
        for norma in ("PAL", "NTSC"):
            q = ayuda.informes_calidad(senal(norma, 1.2))
            self.assertGreaterEqual(len(q), 2)
            campos, lineas, snr, perdidos, _ = q[-1]
            self.assertGreaterEqual(campos, 90, norma)
            self.assertGreaterEqual(lineas, 90, norma)
            self.assertGreater(snr, 30, norma)
            self.assertEqual(perdidos, 0, norma)

    def test_el_ruido_baja_el_snr(self):
        limpia = ayuda.informes_calidad(senal("PAL", 1.2))[-1]
        poco = ayuda.informes_calidad(senal("PAL", 1.2, 0.1))[-1]
        mas = ayuda.informes_calidad(senal("PAL", 1.2, 0.25))[-1]
        self.assertGreater(limpia[2], poco[2] + 10)
        self.assertGreater(poco[2], mas[2] + 3)
        self.assertLess(mas[2], 25)

    def test_enganche_parcial(self):
        # al borde de lo decodificable se pierden campos: el enganche tiene que bajar
        # 0.37 = 0.33 * raiz(20/16): el mismo ruido por MHz que a 16 MS/s
        q = ayuda.informes_calidad(senal("PAL", 2.0, 0.37))[-1]
        self.assertLess(q[0], 70)
        self.assertGreater(q[3], 0, "tiene que contar los campos perdidos")

    def test_solo_ruido_no_engancha(self):
        for sigma in (5, 20, 60):
            q = ayuda.informes_calidad(ruido(sigma))
            self.assertTrue(q, "tiene que informar igual sin video")
            for campos, lineas, snr, perdidos, _ in q:
                self.assertEqual((campos, lineas, snr), (0, 0, None), f"sigma {sigma}")

    def test_silencio_no_engancha(self):
        for campos, lineas, snr, *_ in ayuda.informes_calidad(np.zeros(32_000_000, np.int8)):
            self.assertEqual((campos, lineas, snr), (0, 0, None))

    def test_video_entre_ruido(self):
        v = senal("PAL", 1.2)
        q = ayuda.informes_calidad(np.concatenate([ruido(20, 1.0), v]))
        self.assertEqual(q[0][0], 0)        # arranca sin video
        self.assertGreaterEqual(q[-1][0], 80)   # y engancha cuando aparece


class GrabacionIQ(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        motor.compilar()

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.iq = generar("PAL", 0.4)
        self.fuente = self.dir / "fuente.bin"
        self.iq.tofile(self.fuente)

    def tearDown(self):
        self.tmp.cleanup()

    def test_ida_y_vuelta_exacta(self):
        salida = self.dir / "rec.sigmf-data"
        mensajes = ayuda.mensajes(self.iq, "-G", str(salida), "-f", "5732")
        original = self.iq.tobytes()
        grabado = salida.read_bytes()
        self.assertEqual(grabado, original[:len(grabado)])
        self.assertGreater(len(grabado), len(original) - 65536)     # solo falta el ultimo bloque parcial
        estados = [motor.grabacion(d) for t, d in mensajes if t == b"R"]
        self.assertEqual(estados[-1][:3], (0, len(grabado), 0))

        meta = json.loads(salida.with_suffix(".sigmf-meta").read_text())
        g = meta["global"]
        self.assertEqual((g["core:datatype"], g["core:sample_rate"], g["core:hw"]),
                         ("ci8", 20_000_000, "HackRF One"))
        self.assertEqual(meta["captures"][0]["core:sample_start"], 0)
        self.assertEqual(meta["captures"][0]["core:frequency"], 5_732_000_000)
        self.assertRegex(meta["captures"][0]["core:datetime"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")

    def test_lo_grabado_se_reproduce(self):
        salida = self.dir / "rec.sigmf-data"
        ayuda.mensajes(self.iq, "-G", str(salida))
        antes = [m for m in ayuda.mensajes(self.iq) if m[0] == b"V"]
        despues = [m for m in ayuda.mensajes(np.fromfile(salida, np.int8)) if m[0] == b"V"]
        self.assertGreater(len(antes), 15)
        self.assertGreaterEqual(len(despues), len(antes) - 1)
        self.assertEqual(motor.video(despues[3][1])[:3], ("PAL", 640, 288))

    def test_resolver_acepta_data_meta_y_bin(self):
        salida = self.dir / "rec.sigmf-data"
        ayuda.mensajes(self.iq, "-G", str(salida), "-f", "5800")
        for nombre in ("rec.sigmf-data", "rec.sigmf-meta"):
            self.assertEqual(sigmf.resolver(self.dir / nombre), (salida, 5800))
        self.assertEqual(sigmf.resolver(self.fuente), (self.fuente, None))
        with self.assertRaises(sigmf.ErrorCaptura):
            sigmf.resolver(self.dir / "no_existe.sigmf-meta")

    def test_resolver_rechaza_formatos_que_no_sirven(self):
        (self.dir / "x.sigmf-data").write_bytes(b"\0" * 10)
        for glob, texto in (({"core:datatype": "cf32_le", "core:sample_rate": 20e6}, "cf32"),
                            ({"core:datatype": "ci8", "core:sample_rate": 8e6}, "8")):
            (self.dir / "x.sigmf-meta").write_text(json.dumps({"global": glob, "captures": []}))
            with self.assertRaisesRegex(sigmf.ErrorCaptura, texto):
                sigmf.resolver(self.dir / "x.sigmf-meta")
        (self.dir / "x.sigmf-meta").write_text("esto no es json")
        with self.assertRaises(sigmf.ErrorCaptura):
            sigmf.resolver(self.dir / "x.sigmf-meta")

    def test_orden_grabar_cambiar_frecuencia_y_parar(self):
        m = motor.Motor(["-a", str(self.fuente)])
        try:
            destino = self.dir / "con espacio" / "vivo.sigmf-data"
            destino.parent.mkdir()
            m.grabar_iq(str(destino))
            self._esperar(lambda: m.grabacion[0] == 1)
            time.sleep(0.3)
            m.orden("frec", 5800)
            time.sleep(0.3)
            m.grabar_iq()
            self._esperar(lambda: m.grabacion[0] == 0 and m.grabacion[1] > 0)
        finally:
            m.cerrar()
        datos = destino.read_bytes()
        self.assertEqual(len(datos), m.grabacion[1])
        self.assertGreater(len(datos), 0.4 * 32e6 * 0.5)        # al menos la mitad de lo esperado
        # lo grabado es un tramo contiguo de la fuente (que se repite en bucle)
        fuente = self.iq.tobytes()
        pos = (fuente * 2).find(datos[:65536])
        self.assertGreaterEqual(pos, 0)
        largo = min(len(datos), len(fuente) // 262144 * 262144 - pos)   # el bucle tira el resto
        self.assertEqual(datos[:largo], fuente[pos:pos + largo])
        capturas = json.loads(destino.with_suffix(".sigmf-meta").read_text())["captures"]
        self.assertEqual([c["core:frequency"] for c in capturas][0], 5_658_000_000)
        self.assertIn(5_800_000_000, [c["core:frequency"] for c in capturas])
        self.assertEqual(capturas[0]["core:sample_start"], 0)
        self.assertEqual(sorted(c["core:sample_start"] for c in capturas),
                         [c["core:sample_start"] for c in capturas])

    def test_error_al_crear_el_archivo(self):
        m = motor.Motor(["-a", str(self.fuente)])
        try:
            m.grabar_iq(str(self.dir / "no_existe" / "x.sigmf-data"))
            self._esperar(lambda: m.grabacion[0] == 2)
            self.assertIn("cannot create", m.grabacion[3])
        finally:
            m.cerrar()

    @staticmethod
    def _esperar(condicion, limite=10):
        fin = time.time() + limite
        while not condicion():
            assert time.time() < fin, "el motor no respondio"
            time.sleep(0.02)


class Ajustes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.archivo = Path(self.tmp.name) / "a" / "ajustes.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_sin_archivo_da_los_de_fabrica(self):
        self.assertEqual(ajustes.cargar(self.archivo), ajustes.POR_DEFECTO)

    def test_guardar_y_cargar(self):
        a = dict(ajustes.POR_DEFECTO, freq=5800, banda="F", norma="NTSC", lna=16, vga=40,
                 crf=25, carpeta_grabaciones="/tmp/x")
        ajustes.guardar(a, self.archivo)
        self.assertEqual(ajustes.cargar(self.archivo), a)
        self.assertEqual(json.loads(self.archivo.read_text())["freq"], 5800)

    def test_archivo_roto(self):
        self.archivo.parent.mkdir()
        for texto in ("", "{", "[1, 2]", "null", "\xff\xfe"):
            self.archivo.write_text(texto, encoding="utf-8", errors="ignore")
            self.assertEqual(ajustes.cargar(self.archivo), ajustes.POR_DEFECTO, repr(texto))
        self.archivo.write_bytes(b"\xff\xfe\x00")
        self.assertEqual(ajustes.cargar(self.archivo), ajustes.POR_DEFECTO)

    def test_valores_invalidos_se_ignoran_de_a_uno(self):
        self.archivo.parent.mkdir()
        self.archivo.write_text(json.dumps({
            "freq": "mucho", "banda": "Z", "norma": "SECAM", "lna": 999, "vga": -4,
            "color": "si", "crf": True, "carpeta_grabaciones": 5, "desconocido": 1}))
        self.assertEqual(ajustes.cargar(self.archivo), ajustes.POR_DEFECTO)
        self.archivo.write_text(json.dumps({"freq": 5732, "norma": "PAL", "lna": "x"}))
        r = ajustes.cargar(self.archivo)
        self.assertEqual((r["freq"], r["norma"], r["lna"]), (5732, "PAL", 32))

    def test_respeta_xdg_config_home(self):
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": self.tmp.name}):
            self.assertEqual(ajustes.ruta(), Path(self.tmp.name) / "hackrf-fpv-viewer" / "ajustes.json")
            ajustes.guardar(dict(ajustes.POR_DEFECTO, freq=5917))
            self.assertEqual(ajustes.cargar()["freq"], 5917)

    def test_guardar_en_lugar_imposible_no_falla(self):
        ajustes.guardar(ajustes.POR_DEFECTO, "/proc/no/se/puede/ajustes.json")

    def test_conservar_claves(self):
        ajustes.guardar(dict(ajustes.POR_DEFECTO, freq=5800, banda="F"), self.archivo)
        ajustes.guardar(dict(ajustes.POR_DEFECTO, freq=5658, banda="R", vga=10), self.archivo,
                        conservar=("freq", "banda"))
        r = ajustes.cargar(self.archivo)
        self.assertEqual((r["freq"], r["banda"], r["vga"]), (5800, "F", 10))

    def test_la_linea_de_comandos_manda(self):
        sys.path.insert(0, str(ayuda.RAIZ))
        import visor
        ajustes.guardar(dict(ajustes.POR_DEFECTO, freq=5800, banda="F", vga=40, norma="PAL"),
                        self.archivo)
        with mock.patch.dict(os.environ, {"XDG_CONFIG_HOME": str(self.archivo.parent.parent)}):
            with mock.patch.object(ajustes, "ruta", lambda: self.archivo):
                solo = visor.resolver_ajustes(visor.leer_argumentos([]))
                self.assertEqual((solo["freq"], solo["vga"], solo["norma"]), (5800, 40, "PAL"))
                pisado = visor.resolver_ajustes(visor.leer_argumentos(
                    ["-f", "5732", "-g", "10", "--norma", "auto"]))
                self.assertEqual((pisado["freq"], pisado["banda"], pisado["vga"],
                                  pisado["norma"]), (5732, "R", 10, "Auto"))
                limpio = visor.resolver_ajustes(visor.leer_argumentos(["--sin-ajustes"]))
                self.assertEqual(limpio, ajustes.POR_DEFECTO)

    def test_los_ajustes_viejos_se_ignoran_y_se_borran(self):
        viejos = {"deint": "Bob", "ruido": "Fuerte", "audio": True, "subportadora": "5.5",
                  "deenfasis": True, "color": False, "vga": 30}
        self.archivo.parent.mkdir()
        self.archivo.write_text(json.dumps(viejos))
        c = ajustes.cargar(self.archivo)
        self.assertEqual(c, dict(ajustes.POR_DEFECTO, vga=30))
        for clave in viejos.keys() - {"vga"}:
            self.assertNotIn(clave, c)
        ajustes.guardar(c, self.archivo)
        self.assertEqual(set(json.loads(self.archivo.read_text())), set(ajustes.POR_DEFECTO))

    def test_argumentos_del_motor(self):
        sys.path.insert(0, str(ayuda.RAIZ))
        import visor
        cfg = ajustes.POR_DEFECTO

        def armar(*args):
            return visor.argumentos_motor(visor.leer_argumentos(list(args)), cfg)
        base = armar()                      # cuadro completo y ruido automatico, sin pedir nada
        self.assertEqual(base[base.index("-d") + 1], "2")
        self.assertEqual(base[base.index("-n") + 1], "3")
        for opcion in ("-C", "-e", "-U"):
            self.assertNotIn(opcion, base)
        pedido = armar("--deint", "bob", "--ruido", "fuerte", "--deenfasis", "--sin-color")
        self.assertEqual((pedido[pedido.index("-d") + 1], pedido[pedido.index("-n") + 1]), ("1", "2"))
        self.assertIn("-e", pedido)
        self.assertIn("-C", pedido)
        auto = armar("--sin-ventana", "audio")
        self.assertEqual(auto[auto.index("-U") + 1], "0")
        fija = armar("--sin-ventana", "audio", "--subportadora", "6.0")
        self.assertEqual(fija[fija.index("-U") + 1], "6.0")


class VideoDVR(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def grabar(self, llegadas, demora=0, norma="PAL", cola=None):
        """Manda cuadros en los instantes dados (s) y devuelve (grabador, cuadros escritos)."""
        ayuda.ffmpeg_falso(self.dir, demora)
        rgb = bytes(640 * 288 * 3)
        with mock.patch.dict(os.environ, ayuda.con_ffmpeg(self.dir)):
            g = G.GrabadorVideo(self.dir / "grabaciones")
            g.iniciar(norma)
            t0 = time.monotonic()
            for t in llegadas:
                time.sleep(max(0, t0 + t - time.monotonic()))
                g.agregar((norma, 640, 288, rgb))
            time.sleep(max(0, t0 + llegadas[-1] + 0.01 - time.monotonic()))
            g.detener()
            g.esperar(20)
        return g, g.ruta.stat().st_size / (640 * 480 * 3)

    def test_sin_ffmpeg_avisa(self):
        with mock.patch.dict(os.environ, {"PATH": str(self.dir)}):
            self.assertFalse(G.hay_ffmpeg())
            with self.assertRaisesRegex(OSError, "sudo apt install ffmpeg"):
                G.GrabadorVideo(self.dir).iniciar("PAL")

    def test_cuadros_parejos(self):
        g, cuadros = self.grabar([i / 50 for i in range(100)])
        self.assertAlmostEqual(cuadros, 100, delta=2)
        self.assertFalse(g.error)
        self.assertRegex(g.ruta.name, r"^fpv_\d{8}_\d{6}\.mp4$")

    def test_hueco_se_rellena_para_mantener_el_tiempo(self):
        # 0.5 s de video, 0.6 s sin senal, 0.5 s de video: dura 1.6 s a 50 cuadros/s
        t = [i / 50 for i in range(25)] + [1.1 + i / 50 for i in range(25)]
        _, cuadros = self.grabar(t)
        self.assertAlmostEqual(cuadros, 1.6 * 50, delta=3)

    def test_sobran_cuadros_se_descartan(self):
        g, cuadros = self.grabar([i / 100 for i in range(100)])     # el doble de rapido
        self.assertAlmostEqual(cuadros, 50, delta=3)
        self.assertGreater(g.descartados, 40)

    def test_ntsc_usa_59_94(self):
        _, cuadros = self.grabar([i / 59.94 for i in range(120)], norma="NTSC")
        self.assertAlmostEqual(cuadros, 120, delta=3)

    def test_si_ffmpeg_no_da_abasto_no_se_traba_la_interfaz(self):
        # este ffmpeg tarda 2 s en arrancar: la cola se llena y se descartan cuadros
        ayuda.ffmpeg_falso(self.dir, demora=2)
        rgb = bytes(640 * 288 * 3)
        with mock.patch.dict(os.environ, ayuda.con_ffmpeg(self.dir)):
            g = G.GrabadorVideo(self.dir / "g")
            g.iniciar("PAL")
            peor = 0
            for _ in range(200):
                t = time.perf_counter()
                g.agregar(("PAL", 640, 288, rgb))
                peor = max(peor, time.perf_counter() - t)
                time.sleep(0.005)
            g.detener()
            self.assertLess(peor, 0.01, "agregar() no puede bloquear")
            g.esperar(20)
        self.assertGreater(g.descartados, 0)


class SinVentana(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        motor.compilar()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        generar("PAL", 0.4).tofile(cls.dir / "pal.bin")
        ayuda.ffmpeg_falso(cls.dir)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def visor(self, *args, entorno=None):
        return subprocess.run(
            [sys.executable, VISOR, "--sin-ajustes", "--archivo", str(self.dir / "pal.bin"), *args],
            capture_output=True, text=True, timeout=90, env=entorno)

    def test_no_importa_tkinter(self):
        # con tkinter bloqueado el camino sin ventana tiene que andar igual
        codigo = ("import sys; sys.modules['tkinter'] = None; sys.path.insert(0, %r); import visor; "
                  "visor.main(['--sin-ajustes', '--sin-ventana', 'calidad', '-n', '1.2', "
                  "'--archivo', %r])") % (str(ayuda.RAIZ), str(self.dir / "pal.bin"))
        r = subprocess.run([sys.executable, "-c", codigo], capture_output=True, text=True, timeout=60)
        self.assertNotIn("Traceback", r.stderr)
        self.assertIn("Lock", r.stdout)

    def test_calidad(self):
        r = self.visor("--sin-ventana", "calidad", "-n", "2")
        self.assertEqual(r.returncode, 0, r.stderr)
        filas = [f.split() for f in r.stdout.splitlines()[1:]]
        self.assertGreaterEqual(len(filas), 2)
        self.assertGreaterEqual(int(filas[-1][1]), 90)

    def test_medir(self):
        r = self.visor("--sin-ventana", "medir", "--banda", "A")
        self.assertEqual(r.returncode, 0, r.stderr)
        filas = r.stdout.splitlines()
        self.assertEqual(len(filas), 9)
        self.assertTrue(filas[1].startswith("A1"))
        self.assertIn("5865", filas[1])
        r = self.visor("--sin-ventana", "medir", "--banda", "Q")
        self.assertEqual(r.returncode, 2)

    def test_fotos(self):
        salida = self.dir / "fotos"
        r = self.visor("--sin-ventana", "fotos", "-n", "3", "--salida", str(salida))
        self.assertEqual(r.returncode, 0, r.stderr)
        pngs = sorted(salida.glob("*.png"))
        self.assertEqual(len(pngs), 3)
        from PIL import Image
        with Image.open(pngs[0]) as imagen:
            self.assertEqual(imagen.size, (960, 720))

    def test_iq_y_reproduccion_sigmf(self):
        salida = self.dir / "iq"
        r = self.visor("--sin-ventana", "iq", "-n", "1", "--salida", str(salida))
        self.assertEqual(r.returncode, 0, r.stderr)
        meta = next(salida.glob("*.sigmf-meta"))
        self.assertGreater(meta.with_suffix(".sigmf-data").stat().st_size, 10_000_000)
        # y se puede volver a mirar pasando el .sigmf-meta
        r = subprocess.run([sys.executable, VISOR, "--sin-ajustes", "--sin-ventana", "calidad",
                            "-n", "1.2", "--archivo", str(meta)],
                           capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertGreaterEqual(int(r.stdout.splitlines()[-1].split()[1]), 80)

    def test_video_con_ffmpeg_falso(self):
        r = self.visor("--sin-ventana", "video", "-n", "1.5", "--salida", str(self.dir / "v"),
                       entorno=ayuda.con_ffmpeg(self.dir))
        self.assertEqual(r.returncode, 0, r.stderr)
        mp4 = next((self.dir / "v").glob("*.mp4"))
        self.assertAlmostEqual(mp4.stat().st_size / (640 * 480 * 3), 75, delta=4)

    def test_video_sin_ffmpeg_avisa(self):
        entorno = dict(os.environ, PATH="/usr/bin:/bin")
        if subprocess.run(["which", "ffmpeg"], env=entorno, capture_output=True).returncode == 0:
            self.skipTest("ffmpeg instalado en el sistema")
        r = self.visor("--sin-ventana", "video", "-n", "1", entorno=entorno)
        self.assertEqual(r.returncode, 3)
        self.assertIn("sudo apt install ffmpeg", r.stderr)

    def test_archivo_inexistente(self):
        r = self.visor("--archivo", str(self.dir / "no.sigmf-meta"), "--sin-ventana", "calidad")
        self.assertNotEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
