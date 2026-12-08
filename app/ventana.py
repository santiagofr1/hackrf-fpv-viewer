"""Ventana principal: video grande a la izquierda, panel de control a la derecha."""
import time
import tkinter as tk
from pathlib import Path

from PIL import Image

from . import tema as T
from .canales import BANDAS, banda_de
from .video import BarraEstado, VistaVideo
from .widgets import Ajuste, Boton, FilaCanal, Frecuencia, Interruptor, Segmentado

CAPTURAS = Path(__file__).resolve().parent.parent / "capturas"
SIN_VIDEO = "Sin video"


class Ventana:
    def __init__(self, motor, mhz, lna, vga):
        self.motor = motor
        self.mhz, self.lna, self.vga = mhz, lna, vga
        self.color = True
        self.banda = banda_de(mhz)
        self.norma_actual = ""
        self.ultimo_cuadro = 0.0
        self.fps = 0
        self.aviso, self.aviso_hasta = "", 0.0
        self._cuenta = (time.time(), 0)
        self._niveles_vistos = {}
        self._hay_video = None

        self.tk = tk.Tk()
        self.tk.title("Visor FPV")
        self.tk.configure(bg=T.FONDO)
        T.cargar_fuentes()
        self._geometria()
        self._armar()
        self._sin_video()
        self._pedir_canales()
        self._actualizar_cabecera()
        self.tk.bind("<Key>", self._tecla)

    # --- armado ---------------------------------------------------------

    def _geometria(self):
        ancho = min(1360, self.tk.winfo_screenwidth() - 80)
        alto = min(800, self.tk.winfo_screenheight() - 100)
        self.tk.geometry(f"{ancho}x{alto}+40+30")
        self.tk.minsize(960, 720)

    def _armar(self):
        panel = tk.Frame(self.tk, bg=T.PANEL, width=T.ANCHO_PANEL)
        panel.pack(side="right", fill="y")
        panel.pack_propagate(False)
        tk.Frame(self.tk, bg=T.LINEA, width=1).pack(side="right", fill="y")

        izquierda = tk.Frame(self.tk, bg=T.FONDO)
        izquierda.pack(side="left", fill="both", expand=True)
        self.estado = BarraEstado(izquierda)
        self.estado.pack(side="bottom", fill="x")
        self.video = VistaVideo(izquierda)
        self.video.pack(side="top", fill="both", expand=True)

        interior = tk.Frame(panel, bg=T.PANEL)
        interior.pack(fill="both", expand=True, padx=T.MARGEN, pady=(16, 10))

        self.cabecera = Frecuencia(interior)
        self.cabecera.pack(anchor="w")

        self._etiqueta(interior, "Banda", 16)
        self.selector_banda = Segmentado(interior, list(BANDAS), self.banda, self._cambiar_banda)
        self.selector_banda.pack(anchor="w")

        self._etiqueta(interior, "Canales", 16)
        self.filas = []
        for i in range(8):
            fila = FilaCanal(interior, i, self._canal)
            fila.pack(anchor="w", pady=1)
            self.filas.append(fila)

        self._etiqueta(interior, "Formato de video", 16)
        self.selector_norma = Segmentado(
            interior, ["Auto", "PAL", "NTSC"], "Auto",
            lambda v: self.motor.orden("norma", v.lower()))
        self.selector_norma.pack(anchor="w")

        self.ajuste_frec = Ajuste(interior, "Sintonía fina", "1 MHz", self._fina)
        self.ajuste_frec.pack(anchor="w", pady=(16, 0))
        self.ajuste_gan = Ajuste(interior, "Ganancia VGA", f"{self.vga} dB", self._ganancia)
        self.ajuste_gan.pack(anchor="w", pady=(6, 0))

        fila = tk.Frame(interior, bg=T.PANEL)
        fila.pack(anchor="w", pady=(6, 0))
        medio = (T.ANCHO_UTIL - 6) // 2
        self.interruptor_color = Interruptor(fila, "Color", True, self._alternar_color, medio, 40)
        self.interruptor_color.pack(side="left")
        Boton(fila, "Captura", self._capturar, medio, 40, atajo="S").pack(side="left", padx=(6, 0))

    def _etiqueta(self, padre, texto, arriba):
        tk.Label(padre, text=texto, bg=T.PANEL, fg=T.APAGADO, font=T.F["etiqueta"],
                 anchor="w").pack(anchor="w", pady=(arriba, 6))

    # --- acciones -------------------------------------------------------

    def _cambiar_banda(self, banda):
        self.banda = banda
        self._pedir_canales()

    def _pedir_canales(self):
        self.motor.orden("canales", *BANDAS[self.banda])
        self._dibujar_canales()

    def _canal(self, i):
        self.sintonizar(BANDAS[self.banda][i])

    def sintonizar(self, mhz):
        self.mhz = mhz
        self.motor.orden("frec", mhz)
        self.motor.cuadro = None
        self.ultimo_cuadro = 0.0
        self._sin_video()
        self._dibujar_canales()
        self._actualizar_cabecera()

    def _fina(self, paso):
        self.sintonizar(self.mhz + paso)

    def _ganancia(self, paso):
        self.vga = min(max(self.vga + 4 * paso, 0), 62)
        self.motor.orden("ganancia", self.lna, self.vga)
        self.ajuste_gan.poner(f"{self.vga} dB")

    def _alternar_color(self):
        self.color = not self.color
        self.motor.orden("color", int(self.color))
        self.interruptor_color.poner(self.color)

    def _capturar(self):
        imagen = self.video.fuente
        if imagen is None:
            self._avisar("No hay video para guardar")
            return
        CAPTURAS.mkdir(exist_ok=True)
        destino = CAPTURAS / time.strftime("fpv_%Y%m%d_%H%M%S.png")
        imagen.resize((960, 720), Image.BILINEAR).save(destino)
        print("guardada", destino)
        self._avisar(f"Captura guardada: {destino.name}")

    def _avisar(self, texto):
        self.aviso, self.aviso_hasta = texto, time.time() + 3

    def _tecla(self, evento):
        k = evento.keysym
        if k == "q":
            self.tk.destroy()
        elif k == "c":
            self._alternar_color()
        elif k == "s":
            self._capturar()
        elif len(k) == 1 and k in "12345678":
            self._canal(int(k) - 1)
        elif k in ("Left", "Right"):
            self._fina(1 if k == "Right" else -1)
        elif k in ("Up", "Down"):
            self._ganancia(1 if k == "Up" else -1)

    # --- dibujo ---------------------------------------------------------

    def _sin_video(self):
        self.video.vaciar(SIN_VIDEO, f"Esperando señal en {self.mhz} MHz")

    def _actualizar_cabecera(self):
        canales = BANDAS[self.banda]
        nombre = f"{self.banda}{canales.index(self.mhz) + 1}" if self.mhz in canales else ""
        if not nombre:
            nombre = next((f"{b}{c.index(self.mhz) + 1}" for b, c in BANDAS.items() if self.mhz in c), "")
        self.cabecera.poner(self.mhz, nombre)

    def _dibujar_canales(self):
        for i, fila in enumerate(self.filas):
            mhz = BANDAS[self.banda][i]
            fila.poner(f"{self.banda}{i + 1}", mhz, self.motor.niveles.get(mhz), mhz == self.mhz)

    def _datos_estado(self, hay_video):
        nivel = self.motor.nivel
        return dict(
            error=self.motor.error,
            aviso=self.aviso if time.time() < self.aviso_hasta else "",
            video=hay_video, norma=self.norma_actual, fps=self.fps,
            nivel=nivel[0] if nivel else None, satura=bool(nivel and nivel[1]),
            lna=self.lna, vga=self.vga)

    def _tick(self):
        ahora = time.time()
        cuadro, self.motor.cuadro = self.motor.cuadro, None
        if cuadro:
            self.norma_actual, ancho, alto, rgb = cuadro
            self.video.mostrar(Image.frombuffer("RGB", (ancho, alto), rgb, "raw", "RGB", 0, 1))
            self.ultimo_cuadro = ahora
        hay_video = ahora - self.ultimo_cuadro < 1
        if not hay_video and self._hay_video is not False:
            self._sin_video()
        self._hay_video = hay_video
        if self.motor.niveles != self._niveles_vistos:
            self._niveles_vistos = dict(self.motor.niveles)
            self._dibujar_canales()
        desde, cuantos = self._cuenta
        if ahora - desde >= 1:
            self.fps = round((self.motor.cuadros - cuantos) / (ahora - desde))
            self._cuenta = (ahora, self.motor.cuadros)
        self.estado.actualizar(self._datos_estado(hay_video))
        self.tk.after(3, self._tick)

    def correr(self):
        self.tk.after(10, self._tick)
        self.tk.mainloop()
