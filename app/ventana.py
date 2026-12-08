"""Interfaz grafica: video a la izquierda, canales y formato a la derecha."""
import time
import tkinter as tk
from pathlib import Path

from PIL import Image, ImageTk

from .canales import BANDAS, banda_de

TAMANO = (960, 720)
HAY_SENAL = 10      # dB sobre el ruido a partir de los cuales se marca el canal
CAPTURAS = Path(__file__).resolve().parent.parent / "capturas"


class Ventana:
    def __init__(self, motor, mhz, lna, vga):
        self.motor = motor
        self.mhz, self.lna, self.vga = mhz, lna, vga
        self.color = True
        self.norma_actual = ""
        self.ultimo_cuadro = 0.0
        self.fps = 0
        self._cuenta = (time.time(), 0)
        self._niveles_vistos = {}

        self.tk = tk.Tk()
        self.tk.title("Visor FPV")
        self.banda = tk.StringVar(value=banda_de(mhz))
        self.norma = tk.StringVar(value="Auto")
        self.negro = Image.new("RGB", TAMANO)
        self.imagen = self.negro
        self._armar()
        self._mostrar(self.negro)
        self._pedir_canales()
        self.tk.bind("<Key>", self._tecla)

    # --- armado ---------------------------------------------------------

    def _armar(self):
        izquierda = tk.Frame(self.tk)
        izquierda.pack(side="left")
        self.pantalla = tk.Label(izquierda, bg="black", bd=0)
        self.pantalla.pack()
        self.estado = tk.Label(izquierda, anchor="w")
        self.estado.pack(fill="x")

        panel = tk.Frame(self.tk, padx=8, pady=8)
        panel.pack(side="left", fill="y")
        tk.Label(panel, text="Banda").pack(anchor="w")
        self._selector(panel, self.banda, list(BANDAS), 2, self._pedir_canales)

        tk.Label(panel, text="Canales").pack(anchor="w", pady=(10, 0))
        self.filas = []
        for i in range(8):
            fila = tk.Frame(panel)
            fila.pack(anchor="w", pady=1)
            boton = tk.Button(fila, width=10, anchor="w", takefocus=0,
                              command=lambda i=i: self._canal(i))
            boton.pack(side="left")
            barra = tk.Canvas(fila, width=112, height=22, highlightthickness=0)
            barra.pack(side="left", padx=(6, 0))
            self.filas.append((boton, barra))

        tk.Label(panel, text="Formato de video").pack(anchor="w", pady=(14, 0))
        self._selector(panel, self.norma, ["Auto", "PAL", "NTSC"], 5,
                       lambda: self.motor.orden("norma", self.norma.get().lower()))

    def _selector(self, padre, variable, opciones, ancho, accion):
        caja = tk.Frame(padre)
        caja.pack(anchor="w")
        for texto in opciones:
            tk.Radiobutton(caja, text=texto, value=texto, variable=variable, width=ancho,
                           indicatoron=False, takefocus=0, command=accion).pack(side="left")

    # --- acciones -------------------------------------------------------

    def _pedir_canales(self):
        self.motor.orden("canales", *BANDAS[self.banda.get()])
        self._dibujar_canales()

    def _canal(self, i):
        self.sintonizar(BANDAS[self.banda.get()][i])

    def sintonizar(self, mhz):
        self.mhz = mhz
        self.motor.orden("frec", mhz)
        self.motor.cuadro = None
        self.ultimo_cuadro = 0.0
        self._mostrar(self.negro)
        self._dibujar_canales()

    def _tecla(self, evento):
        k = evento.keysym
        if k == "q":
            self.tk.destroy()
        elif k == "c":
            self.color = not self.color
            self.motor.orden("color", int(self.color))
        elif k == "s":
            CAPTURAS.mkdir(exist_ok=True)
            destino = CAPTURAS / time.strftime("fpv_%Y%m%d_%H%M%S.png")
            self.imagen.save(destino)
            print("guardada", destino)
        elif len(k) == 1 and k in "12345678":
            self._canal(int(k) - 1)
        elif k in ("Left", "Right"):
            self.sintonizar(self.mhz + (1 if k == "Right" else -1))
        elif k in ("Up", "Down"):
            self.vga = min(max(self.vga + (4 if k == "Up" else -4), 0), 62)
            self.motor.orden("ganancia", self.lna, self.vga)

    # --- dibujo ---------------------------------------------------------

    def _mostrar(self, imagen):
        self.imagen = imagen
        foto = ImageTk.PhotoImage(imagen)
        self.pantalla.configure(image=foto)
        self.pantalla.image = foto

    def _dibujar_canales(self):
        banda = self.banda.get()
        for i, (boton, barra) in enumerate(self.filas):
            mhz = BANDAS[banda][i]
            db = self.motor.niveles.get(mhz)
            elegido = mhz == self.mhz
            boton.configure(text=f"{banda}{i + 1}   {mhz}",
                            relief="sunken" if elegido else "raised",
                            bg="#bcd6ff" if elegido else "#e8e8e8")
            barra.delete("all")
            if db is None:
                barra.create_text(4, 11, anchor="w", text="...", fill="#777")
                continue
            hay = db >= HAY_SENAL
            largo = int(max(0, min(db, 40)) / 40 * 60)
            barra.create_rectangle(0, 5, 60, 17, fill="#dddddd", width=0)
            barra.create_rectangle(0, 5, largo, 17, fill="#1f9d45" if hay else "#999999", width=0)
            barra.create_text(66, 11, anchor="w", text=f"{max(db, 0):.0f} dB",
                              fill="#126b2d" if hay else "#777777")

    def _texto_estado(self, hay_video):
        if self.motor.error:
            return self.motor.error
        nivel = ""
        if self.motor.nivel:
            medio, satura = self.motor.nivel
            nivel = "SATURA, bajar ganancia" if satura else f"nivel {medio:.0f}"
        video = f"{self.norma_actual} OK {self.fps} fps" if hay_video else "SIN VIDEO"
        return f"{self.mhz} MHz | LNA {self.lna} VGA {self.vga} | {nivel} | {video}"

    def _tick(self):
        ahora = time.time()
        cuadro, self.motor.cuadro = self.motor.cuadro, None
        if cuadro:
            self.norma_actual, ancho, alto, rgb = cuadro
            imagen = Image.frombuffer("RGB", (ancho, alto), rgb, "raw", "RGB", 0, 1)
            self._mostrar(imagen.resize(TAMANO, Image.BILINEAR))
            self.ultimo_cuadro = ahora
        hay_video = ahora - self.ultimo_cuadro < 1
        if not hay_video and self.imagen is not self.negro:
            self._mostrar(self.negro)
        if self.motor.niveles != self._niveles_vistos:
            self._niveles_vistos = dict(self.motor.niveles)
            self._dibujar_canales()
        desde, cuantos = self._cuenta
        if ahora - desde >= 1:
            self.fps = round((self.motor.cuadros - cuantos) / (ahora - desde))
            self._cuenta = (ahora, self.motor.cuadros)
        self.estado.configure(text=self._texto_estado(hay_video))
        self.tk.after(3, self._tick)

    def correr(self):
        self.tk.after(10, self._tick)
        self.tk.mainloop()
