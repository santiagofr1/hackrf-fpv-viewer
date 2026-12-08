"""Panel inferior: una cascada (waterfall) grande con el eje de frecuencias y los canales marcados.
Vista Ventana: lo que ve la radio alrededor de la frecuencia sintonizada, una fila por espectro.
Vista Banda: toda la banda; cada escaneo completo agrega una fila (la mas nueva arriba) y las
senales halladas en el ultimo se marcan para sintonizarlas con un click."""
import tkinter as tk

from . import tema as T
from .cascada import Cascada, columnas
from .widgets import Segmentado
from ..nucleo import canales

ALTO_MIN = 170
X0, DER = 46, 16            # margen izquierdo y derecho
CAB = 34                    # alto de la cabecera (rango y selector de vista)
Y0 = CAB + 16               # donde empiezan las marcas de canal (arriba de la cascada)
BAJO = 24                   # espacio bajo la cascada para los numeros del eje
RANGO_DB = 50.0             # la escala de colores va de piso-3 a piso+47 dB
FILAS_BANDA = 8             # alto en pixeles de cada escaneo en la cascada de la banda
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
        self._rango_banda = None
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
        """Un escaneo completo: agrega una fila a la cascada de la banda."""
        f0, paso, db = perfil
        rango = (round(f0, 1), len(db))
        if self.historia is not None:
            if rango != self._rango_banda:
                self.historia.vaciar()
            cols = columnas(db, self.pw)
            self.historia.agregar(self._niveles(cols, sorted(cols)[len(cols) // 5]), FILAS_BANDA)
        self._rango_banda = rango
        self.perfil, self.senales = perfil, senales
        self._firma_eje = None
        self._pintar_todo()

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
        self._rango_banda = None
        if self.perfil:                 # el escaneo que habia se repinta como primera fila
            self.poner_barrido(self.perfil, self.senales)
        self.delete("all")
        self.create_window(self.ancho - 16, 3, anchor="ne", window=self.selector)
        self._firma_eje = None
        self._pintar_todo()

    def _x(self, mhz):
        a, b = self._rango()
        return X0 + (mhz - a) / (b - a) * self.pw

    def _rango(self):
        if self.modo == "banda" and self.perfil:
            f0, paso, db = self.perfil
            return f0, f0 + paso * len(db)
        if self.modo == "banda":
            return 5620.0, 5960.0
        c = self.centro if self.centro is not None else (self.sintonizado or 5800)
        return c - 8, c + 8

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
        """Vista Banda: marca (con su frecuencia) cada senal del ultimo escaneo."""
        self.delete("senales")
        self._marcas = []
        if self.modo != "banda" or not self.perfil:
            return
        abajo = self._arriba_abajo()[1]
        ultimo = -99
        for s in self.senales:
            x = self._x(s.mhz)
            self.create_line(x, Y0 + 14, x, abajo, fill=T.BIEN, dash=(2, 3), tags="senales")
            self.create_image(x, Y0 + 5, image=T.punto(10, T.BIEN), tags="senales")
            if x - ultimo >= 40:
                self.create_text(x + 9, Y0 + 5, text=f"{s.mhz:.0f}", font=T.F["numero_chico"],
                                 fill=T.TEXTO, anchor="w", tags="senales")
                ultimo = x
            self._marcas.append((x, s.mhz))

    # --- dibujo dinamico ----------------------------------------------

    def _niveles(self, cols, piso):
        """Valores 0-255 de la paleta para cada columna (dB sobre el ruido mostrado)."""
        return bytes(int(max(0.0, min(255.0, (v - piso + 3) / RANGO_DB * 255))) for v in cols)

    def mostrar_vivo(self, centro, bins):
        """Un espectro nuevo de la ventana sintonizada (bins = dB por bin)."""
        if not self.ancho:
            return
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
        piso = sorted(cols)[len(cols) // 5]
        self.piso = piso if self.piso is None else self.piso + SUAVE * (piso - self.piso)
        self.cascada.agregar(self._niveles(cols, self.piso))

    def _click(self, evento):
        if self.modo != "banda" or not Y0 - 6 <= evento.y < self._arriba_abajo()[1]:
            return
        cerca = [(abs(x - evento.x), mhz) for x, mhz in self._marcas if abs(x - evento.x) < 12]
        if cerca:
            self.al_sintonizar(min(cerca)[1])
