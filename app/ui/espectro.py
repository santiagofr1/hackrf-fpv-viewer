"""Panel inferior: una cascada (waterfall) grande con el eje de frecuencias y los canales marcados.
Vista Ventana: lo que ve la radio alrededor de la frecuencia sintonizada, una fila por espectro.
Vista Banda: toda la banda, siempre viva: cada 0.25 s se arma una fila (la mas nueva arriba) con
lo ultimo medido en cada frecuencia (la ventana sintonizada, los canales que mide el medidor sin
cortar el video y los escaneos completos). Las senales halladas se marcan para sintonizarlas
con un click, y con video tambien se marca el canal sintonizado."""
import time
import tkinter as tk

from . import tema as T
from .cascada import Cascada, columnas
from .widgets import Segmentado
from ..nucleo import banda as banda_viva, canales
from ..nucleo.escaner import Senal

ALTO_MIN = 170
X0, DER = 46, 16            # margen izquierdo y derecho
CAB = 34                    # alto de la cabecera (rango y selector de vista)
Y0 = CAB + 16               # donde empiezan las marcas de canal (arriba de la cascada)
BAJO = 24                   # espacio bajo la cascada para los numeros del eje
FILAS_BANDA = 2             # alto en pixeles de cada fila de la cascada de la banda
CADA_FILA = 0.25            # segundos entre filas de la banda (4 por segundo)
PERCENTIL_VIVO = 0.05       # el ruido de la ventana en vivo (la portadora ocupa casi toda)
SUAVE = 0.12                # filtro del piso de ruido mostrado
VISTAS = ("Window", "Band")


class PanelEspectro(tk.Canvas):
    def __init__(self, padre, al_sintonizar, al_modo=lambda m: None):
        super().__init__(padre, height=ALTO_MIN, bg=T.PANEL, bd=0, highlightthickness=0, takefocus=0)
        self.al_sintonizar, self.al_modo = al_sintonizar, al_modo
        self.modo = "vivo"
        self.ancho = self.alto = 0
        self.pw = 1                     # ancho de la zona de dibujo
        self.centro = None              # MHz del centro de la ventana en vivo
        self.sintonizado = None
        self.banda = "R"                # banda elegida (para nombrar sus canales)
        self.perfil = None              # (f0, paso, dB) del ultimo escaneo
        self.senales = []
        self.piso = None
        self.cascada = None             # vista Ventana
        self.historia = None            # vista Banda
        self.compuesta = banda_viva.BandaViva()
        self.con_video = False
        self._vivo = None               # ultimo espectro de la ventana, aun sin pasar a la banda
        self._ultima_fila = 0.0
        self._marcas = []               # (x, mhz) de las senales marcadas
        self._firma_eje = None
        self.selector = Segmentado(self, list(VISTAS), VISTAS[0], self._elegir, 170, 28)
        self.bind("<Configure>", self._ajustar)
        self.bind("<Button-1>", self._click)

    # --- estado ---------------------------------------------------------

    def _elegir(self, texto):
        self.poner_modo("vivo" if texto == VISTAS[0] else "banda")
        self.al_modo(self.modo)

    def poner_modo(self, modo):
        if modo != self.modo:
            self.modo = modo
            self.selector.poner(VISTAS[0] if modo == "vivo" else VISTAS[1])
            self._firma_eje = None
            self._pintar_todo()

    def poner_sintonizado(self, mhz, banda):
        if (mhz, banda) != (self.sintonizado, self.banda):
            self.sintonizado, self.banda = mhz, banda
            self._firma_eje = None
            self._pintar_todo()

    def poner_barrido(self, perfil, senales):
        """Un escaneo completo: entra a la banda compuesta y se marcan sus senales."""
        self.compuesta.poner_perfil(perfil[0], perfil[2], time.time())
        self.perfil, self.senales = perfil, senales
        self._firma_eje = None
        self._pintar_todo()

    def poner_canal(self, centro, bins):
        """Espectro de un canal que midio el medidor (sin cortar el video)."""
        self.compuesta.poner_salto(centro, bins, time.time())

    def poner_video(self, hay):
        if hay != self.con_video:
            self.con_video = hay
            self._pintar_senales()

    def avanzar(self, ahora=None):
        """Agrega una fila a la cascada de la banda si ya toca (4 por segundo)."""
        ahora = time.time() if ahora is None else ahora
        if not self.ancho or ahora - self._ultima_fila < CADA_FILA:
            return
        self._ultima_fila = ahora
        if self._vivo:
            self.compuesta.poner_salto(*self._vivo, ahora)
            self._vivo = None
        r = self.compuesta.fila(ahora)
        if r:
            self.historia.agregar(banda_viva.niveles(columnas(r[0], self.pw), r[1]), FILAS_BANDA)

    # --- geometria ------------------------------------------------------

    def _arriba_abajo(self):
        return Y0 + 6, max(self.alto - BAJO, Y0 + 30)

    def _ajustar(self, evento):
        if (evento.width, evento.height) == (self.ancho, self.alto):
            return
        self.ancho, self.alto = evento.width, evento.height
        self.pw = max(self.ancho - X0 - DER, 100)
        arriba, abajo = self._arriba_abajo()
        self.cascada = Cascada(self.pw, abajo - arriba)
        self.historia = Cascada(self.pw, abajo - arriba)
        self.delete("all")
        self.create_window(self.ancho - 16, 3, anchor="ne", window=self.selector)
        self._firma_eje = None
        self._pintar_todo()

    def _x(self, mhz):
        a, b = self._rango()
        return X0 + (mhz - a) / (b - a) * self.pw

    def _rango(self):
        if self.modo == "banda":
            return self.compuesta.desde, self.compuesta.hasta
        c = self.centro if self.centro is not None else (self.sintonizado or 5800)
        return c - 10, c + 10

    # --- dibujo estatico --------------------------------------------------

    def _pintar_todo(self):
        if not self.ancho:
            return
        self._eje()
        self._cabecera()
        self._pintar_senales()

    def _cabecera(self):
        self.delete("cab")
        a, b = self._rango()
        self.create_text(X0, CAB // 2 + 1, text=f"{a:.0f} – {b:.0f} MHz", font=T.F["numero_chico"],
                         fill=T.APAGADO, anchor="w", tags="cab")

    def _eje(self):
        firma = (self.modo, self._rango(), self.sintonizado, self.banda, self.ancho, self.alto)
        if firma == self._firma_eje:
            return
        self._firma_eje = firma
        self.delete("eje")
        a, b = self._rango()
        banda = self.modo == "banda"
        arriba, abajo = self._arriba_abajo()
        foto = (self.historia if banda else self.cascada).foto
        self.create_rectangle(X0, arriba, X0 + self.pw, abajo, fill=T.FONDO, outline=T.LINEA,
                              tags="eje")
        self.create_image(X0, arriba, anchor="nw", image=foto, tags="eje")
        paso = 20 if banda else 2
        for f in range(int(a // paso + 1) * paso, int(b) + 1, paso):
            x = self._x(f)
            self.create_line(x, abajo, x, abajo + 4, fill=T.APAGADO, tags="eje")
            if not X0 + 20 < x < X0 + self.pw - 20:
                continue
            self.create_text(x, abajo + 14, text=str(f), font=T.F["numero_chico"], fill=T.APAGADO,
                             tags="eje")
        self._canales(a, b, banda)
        if self.sintonizado is not None and a <= self.sintonizado <= b:
            x = self._x(self.sintonizado)
            self.create_line(x, Y0, x, abajo, fill=T.ACENTO, dash=(4, 3), tags=("eje", "marca"))

    def _canales(self, a, b, banda):
        """Marcas de los canales estandar que caen en la ventana; en la vista Ventana los nombra."""
        ultimo = -99
        for f in sorted({f for c in canales.BANDAS.values() for f in c if a <= f <= b}):
            x = self._x(f)
            propios = canales.nombres(f)
            nombre = next((n for n in propios if n[0] == self.banda), propios[0])
            self.create_line(x, Y0 + 2, x, Y0 + 6, fill=T.APAGADO, tags="eje")
            if not banda and x - ultimo >= 30:
                self.create_text(x, Y0 - 4, text=nombre, font=T.F["numero_chico"],
                                 fill=T.APAGADO, tags="eje")
                ultimo = x

    def _pintar_senales(self):
        """Vista Banda: marca (con su frecuencia) cada senal del ultimo escaneo y, con video, el
        canal sintonizado."""
        self.delete("senales")
        self._marcas = []
        if self.modo != "banda" or not self.ancho:
            return
        abajo = self._arriba_abajo()[1]
        ultimo = -99
        propia = [Senal(self.sintonizado, 0, 0, None)] if self.con_video and self.sintonizado else []
        for s in sorted(propia + list(self.senales), key=lambda s: s.mhz):
            if s in propia:
                if any(abs(o.mhz - s.mhz) < 3 for o in self.senales):
                    continue
            x = self._x(s.mhz)
            self.create_line(x, Y0 + 14, x, abajo, fill=T.BIEN, dash=(2, 3), tags="senales")
            self.create_image(x, Y0 + 5, image=T.punto(10, T.BIEN), tags="senales")
            if x - ultimo >= 40:
                self.create_text(x + 9, Y0 + 5, text=f"{s.mhz:.0f}", font=T.F["numero_chico"],
                                 fill=T.TEXTO, anchor="w", tags="senales")
                ultimo = x
            if s not in propia:
                self._marcas.append((x, s.mhz))

    # --- dibujo dinamico ----------------------------------------------

    def mostrar_vivo(self, centro, bins):
        """Un espectro nuevo de la ventana sintonizada (bins = dB por bin)."""
        if not self.ancho:
            return
        self._vivo = (centro, bins)
        if centro != self.centro:
            self.centro = centro
            self._firma_eje = None
            self.piso = None
            self.cascada.vaciar()
            self._cabecera()
        if self.modo != "vivo":
            return
        self._eje()
        cols = columnas(bins, self.pw)
        piso = banda_viva.percentil(cols, PERCENTIL_VIVO)
        self.piso = piso if self.piso is None else self.piso + SUAVE * (piso - self.piso)
        self.cascada.agregar(banda_viva.niveles(cols, self.piso))

    def _click(self, evento):
        if self.modo != "banda" or not Y0 - 6 <= evento.y < self._arriba_abajo()[1]:
            return
        cerca = [(abs(x - evento.x), mhz) for x, mhz in self._marcas if abs(x - evento.x) < 12]
        if cerca:
            self.al_sintonizar(min(cerca)[1])
