"""Panel de espectro: la ventana sintonizada en vivo (linea y cascada) o, despues de un
escaneo, el perfil de toda la banda con las senales encontradas."""
import tkinter as tk

from . import tema as T
from .cascada import Cascada, columnas
from .widgets import Boton, Segmentado
from ..nucleo import canales

ALTO = 190
X0, DER = 46, 16            # margen izquierdo (escala de dB) y derecho
CAB = 34                    # alto de la cabecera
Y0, Y1 = CAB + 2, CAB + 66  # zona de la linea de espectro
RANGO_DB = 50.0             # alto de la linea, de piso-3 a piso+47
CASCADA = (Y1 + 4, Y1 + 58)
EJE_VIVO, EJE_BANDA = Y1 + 62, Y1 + 6
FILAS_Y = (Y1 + 24, Y1 + 54)    # filas de la lista de senales (modo banda)
ANCHO_FICHA = 170           # ancho minimo de cada ficha de la lista (define cuantas por fila)
SUAVE = 0.12                # filtro del piso de ruido mostrado


class PanelEspectro(tk.Canvas):
    def __init__(self, padre, al_sintonizar, al_escanear, al_modo):
        super().__init__(padre, height=ALTO, bg=T.PANEL, bd=0, highlightthickness=0, takefocus=0)
        self.al_sintonizar, self.al_modo = al_sintonizar, al_modo
        self.modo = "vivo"
        self.ancho = 0
        self.pw = 1                     # ancho de la zona de dibujo
        self.centro = None              # MHz del centro de la ventana en vivo
        self.sintonizado = None
        self.banda = "R"                # banda elegida (para nombrar sus canales en el perfil)
        self.perfil = None              # (f0, paso, dB) del ultimo escaneo
        self.senales = []
        self.progreso = None            # (hechos, total) mientras escanea
        self.piso = None
        self.cascada = None
        self._fichas = []               # (x0, y0, x1, y1, mhz)
        self._firma_eje = None
        self._cols = None
        self.selector = Segmentado(self, ["Ventana", "Banda"], "Ventana", self._elegir, 170, 28)
        self.boton = Boton(self, "Escanear", al_escanear, 130, 28, atajo="E")
        self.bind("<Configure>", self._ajustar)
        self.bind("<Button-1>", self._click)
        self._linea = self._area = None

    # --- estado ---------------------------------------------------------

    def _elegir(self, texto):
        self.poner_modo("vivo" if texto == "Ventana" else "banda")
        self.al_modo(self.modo)

    def poner_modo(self, modo):
        if modo != self.modo:
            self.modo = modo
            self.selector.poner("Ventana" if modo == "vivo" else "Banda")
            self._firma_eje = None
            self._pintar_todo()

    def poner_sintonizado(self, mhz, banda):
        if (mhz, banda) != (self.sintonizado, self.banda):
            self.sintonizado, self.banda = mhz, banda
            self._firma_eje = None
            self._pintar_todo()

    def poner_progreso(self, avance):
        if avance != self.progreso:
            self.progreso = avance
            self._cabecera()

    def poner_barrido(self, perfil, senales):
        self.perfil, self.senales = perfil, senales
        self._firma_eje = None
        self._pintar_todo()

    # --- geometria ------------------------------------------------------

    def _ajustar(self, evento):
        if evento.width == self.ancho:
            return
        self.ancho = evento.width
        self.pw = max(self.ancho - X0 - DER, 100)
        self.cascada = Cascada(self.pw, CASCADA[1] - CASCADA[0])
        self.delete("all")
        self._linea = self._area = None
        self.create_window(self.ancho - 16, 3, anchor="ne", window=self.boton)
        self.create_window(self.ancho - 16 - 130 - 12, 3, anchor="ne", window=self.selector)
        self._firma_eje = None
        self._pintar_todo()

    def _x(self, mhz):
        a, b = self._rango()
        return X0 + (mhz - a) / (b - a) * self.pw

    def _rango(self):
        if self.modo == "banda" and self.perfil:
            f0, paso, db = self.perfil
            return f0, f0 + paso * len(db)
        c = self.centro if self.centro is not None else (self.sintonizado or 5800)
        return c - 8, c + 8

    def _y(self, rel_db):
        alto = Y1 - Y0
        return Y1 - max(0.0, min(1.0, (rel_db + 3) / RANGO_DB)) * alto

    # --- dibujo estatico --------------------------------------------------

    def _pintar_todo(self):
        if not self.ancho:
            return
        self._eje()
        self._cabecera()
        self.delete("senales")
        self._fichas = []
        if self.modo == "banda":
            self._pintar_banda()
        elif self._cols is not None:
            self._pintar_linea(self._cols)

    def _cabecera(self):
        self.delete("cab")
        if not self.ancho:
            return
        self.create_text(X0 - 30, CAB // 2 + 1, text="Espectro", font=T.F["etiqueta"],
                         fill=T.APAGADO, anchor="w", tags="cab")
        a, b = self._rango()
        angosto = self.ancho < 820
        if self.progreso:
            texto, color = (f"Escaneando {self.progreso[0]}/{self.progreso[1]}" if angosto else
                            f"Escaneando la banda  {self.progreso[0]} de {self.progreso[1]}"), T.AVISO
        elif self.modo == "banda" and not self.perfil:
            texto, color = "sin escaneo todavía", T.TENUE
        elif self.modo == "banda":
            n = len(self.senales)
            texto = f"{a:.0f} – {b:.0f} MHz   " + (str(n) if angosto else f"{n} señal{'es' if n != 1 else ''}")
            color = T.TEXTO if n else T.APAGADO
        else:
            texto, color = f"{a:.0f} – {b:.0f} MHz", T.APAGADO
        self.create_text(X0 + 56, CAB // 2 + 1, text=texto, font=T.F["numero_chico"],
                         fill=color, anchor="w", tags="cab")

    def _eje(self):
        firma = (self.modo, self._rango(), self.sintonizado, self.banda, self.ancho)
        if firma == self._firma_eje:
            return
        self._firma_eje = firma
        self.delete("eje")
        self.delete("linea")
        self._linea = self._area = None
        a, b = self._rango()
        banda = self.modo == "banda"
        self.create_rectangle(X0, Y0, X0 + self.pw, Y1, fill=T.FONDO, outline=T.LINEA, tags="eje")
        for db in (0, 20, 40):
            y = self._y(db)
            self.create_line(X0, y, X0 + self.pw, y, fill=T.ELEVADO, tags="eje")
            self.create_text(X0 - 6, y, text=f"+{db}" if db else "0", font=T.F["numero_chico"],
                             fill=T.TENUE, anchor="e", tags="eje")
        paso = 20 if banda else 2
        y_eje = EJE_BANDA if banda else EJE_VIVO
        for f in range(int(a // paso + 1) * paso, int(b) + 1, paso):
            x = self._x(f)
            self.create_line(x, Y0, x, Y1, fill=T.ELEVADO, tags="eje")
            if not X0 + 20 < x < X0 + self.pw - 20:
                continue
            self.create_text(x, y_eje, text=str(f), font=T.F["numero_chico"], fill=T.APAGADO,
                             tags="eje")
        if not banda:
            self.create_rectangle(X0, CASCADA[0], X0 + self.pw, CASCADA[1], fill=T.FONDO,
                                  outline=T.LINEA, tags="eje")
            self.create_image(X0, CASCADA[0], anchor="nw", image=self.cascada.foto, tags="eje")
        self._canales(a, b, banda)
        if self.sintonizado is not None and a <= self.sintonizado <= b:
            x = self._x(self.sintonizado)
            fin = Y1 if banda else CASCADA[1]
            self.create_line(x, Y0, x, fin, fill=T.ACENTO, dash=(4, 3), tags=("eje", "marca"))

    def _canales(self, a, b, banda):
        """Marcas de los canales estandar que caen en la ventana; en la vista en vivo los nombra."""
        ultimo = -99
        for f in sorted({f for c in canales.BANDAS.values() for f in c if a <= f <= b}):
            x = self._x(f)
            propios = canales.nombres(f)
            nombre = next((n for n in propios if n[0] == self.banda), propios[0])
            self.create_line(x, Y0, x, Y0 + 5, fill=T.APAGADO, tags="eje")
            if not banda and x - ultimo >= 30:
                self.create_text(x, Y0 + 12, text=nombre, font=T.F["numero_chico"],
                                 fill=T.APAGADO, tags="eje")
                ultimo = x

    # --- dibujo dinamico ----------------------------------------------

    def _y_lineas(self, cols):
        """Posiciones y de cada columna (dB sobre el ruido mostrado)."""
        s = sorted(cols)
        piso = s[len(s) // 5]
        self.piso = piso if self.piso is None else self.piso + SUAVE * (piso - self.piso)
        return [self._y(v - self.piso) for v in cols]

    def _pintar_linea(self, cols):
        ys = self._y_lineas(cols)
        plano = [0] * (2 * len(ys))
        plano[0::2] = range(X0, X0 + len(ys))
        plano[1::2] = ys
        if self._linea is None:
            self._area = self.create_polygon(0, 0, 0, 0, 0, 0, fill="#1b2740", outline="", tags="linea")
            self._linea = self.create_line(0, 0, 1, 1, fill=T.ACENTO, width=1, tags="linea")
            self.tag_raise("marca")
        self.coords(self._area, X0, Y1, *plano, X0 + len(ys) - 1, Y1)
        self.coords(self._linea, *plano)
        return ys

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
        self._cols = cols
        self._pintar_linea(cols)
        niv = [int(max(0.0, min(255.0, (v - self.piso + 3) / RANGO_DB * 255))) for v in cols]
        self.cascada.agregar(bytes(niv))

    def _pintar_banda(self):
        if not self.perfil:
            self.create_text(X0 + self.pw // 2, (Y0 + Y1) // 2 - 6, tags="senales",
                             text="Apretá Escanear (E) para buscar señales en toda la banda",
                             font=T.F["texto"], fill=T.APAGADO)
            self.create_text(X0 + self.pw // 2, (Y0 + Y1) // 2 + 14, tags="senales",
                             text="El video se interrumpe unos segundos",
                             font=T.F["chico"], fill=T.TENUE)
            return
        f0, paso, db = self.perfil
        cols = columnas(db, self.pw)
        self._pintar_linea(cols)
        for i, s in enumerate(self.senales[:self._por_fila() * 2]):
            x = self._x(s.mhz)
            self.create_line(x, Y0 + 20, x, Y1, fill=T.BIEN, dash=(2, 3), tags="senales")
            self.create_image(x, Y0 + 12, image=T.punto(16, T.BIEN), tags="senales")
            self.create_text(x, Y0 + 12, text=str(i + 1), font=T.F["numero_chico"],
                             fill=T.FONDO, tags="senales")
        self._lista()

    def _por_fila(self):
        return max(2, min(4, (self.pw + 8) // (ANCHO_FICHA + 8)))

    def _lista(self):
        fila = self._por_fila()
        ancho = (self.pw - (fila - 1) * 8) // fila
        for i, s in enumerate(self.senales[:fila * 2]):
            x0 = X0 + (i % fila) * (ancho + 8)
            y0 = FILAS_Y[i // fila] - 12
            activa = self.sintonizado is not None and abs(s.mhz - self.sintonizado) < 1
            self.create_image(x0, y0, anchor="nw", tags="senales", image=T.caja(
                ancho, 24, 6, T.ACENTO_FONDO if activa else T.ELEVADO, T.ACENTO if activa else T.LINEA))
            cy = y0 + 12
            self.create_image(x0 + 14, cy, image=T.punto(16, T.BIEN), tags="senales")
            self.create_text(x0 + 14, cy, text=str(i + 1), font=T.F["numero_chico"],
                             fill=T.FONDO, tags="senales")
            self.create_text(x0 + 30, cy, text=f"{s.mhz:.0f}", font=T.F["numero"], fill=T.TEXTO,
                             anchor="w", tags="senales")
            self.create_text(x0 + 76, cy, text=s.canal or "", font=T.F["canal"], fill=T.APAGADO,
                             anchor="w", tags="senales")
            self.create_text(x0 + ancho - 8, cy, text=f"+{s.db:.0f} dB", font=T.F["numero"],
                             fill=T.BIEN, anchor="e", tags="senales")
            self._fichas.append((x0, y0, x0 + ancho, y0 + 24, s.mhz))
        if len(self.senales) > fila * 2:
            self.create_text(X0 + self.pw, FILAS_Y[1] + 22, anchor="e", tags="senales",
                             text=f"y {len(self.senales) - fila * 2} más, más débiles",
                             font=T.F["chico"], fill=T.TENUE)
        elif not self.senales:
            self.create_text(X0 + self.pw // 2, FILAS_Y[0] + 6, tags="senales",
                             text="No se encontró ninguna señal de video", font=T.F["texto"],
                             fill=T.APAGADO)

    def _click(self, evento):
        if self.modo != "banda":
            return
        for x0, y0, x1, y1, mhz in self._fichas:
            if x0 <= evento.x < x1 and y0 <= evento.y < y1:
                self.al_sintonizar(mhz)
                return
        if Y0 <= evento.y < Y1 and self.senales:       # tambien se puede tocar el marcador
            for s in self.senales[:self._por_fila() * 2]:
                if abs(self._x(s.mhz) - evento.x) < 10:
                    self.al_sintonizar(s.mhz)
                    return
