"""Controles dibujados sobre Canvas: selector, boton, ajuste con -/+, interruptor y fila de canal."""
import tkinter as tk

from . import tema as T

RANGO_DB = 40       # fondo de escala de las barras de senal
HAY_SENAL = 10      # dB sobre el ruido a partir de los cuales se marca el canal


class _Control(tk.Canvas):
    """Canvas que solo se vuelve a dibujar cuando cambia su estado."""

    def __init__(self, padre, ancho, alto, fondo=T.PANEL):
        super().__init__(padre, width=ancho, height=alto, bg=fondo, bd=0,
                         highlightthickness=0, takefocus=0, cursor="hand2")
        self.ancho, self.alto = ancho, alto
        self._firma = None

    def _pintar(self, firma, dibujar):
        if firma != self._firma:
            self._firma = firma
            self.delete("all")
            dibujar()

    def _texto(self, x, y, texto, fuente, color, ancla="w"):
        self.create_text(x, y, text=texto, font=T.F[fuente], fill=color, anchor=ancla)


class Segmentado(_Control):
    """Selector de una opcion entre varias, en una sola pastilla. Con `etiqueta` lleva un
    nombre a la izquierda (ocupa `ancho_etiqueta` pixeles)."""

    def __init__(self, padre, opciones, valor, accion, ancho=T.ANCHO_UTIL, alto=36,
                 etiqueta="", ancho_etiqueta=64):
        super().__init__(padre, ancho, alto)
        self.opciones, self.valor, self.accion = opciones, valor, accion
        self.etiqueta = etiqueta
        self._x0 = 3 + (ancho_etiqueta if etiqueta else 0)     # donde empiezan las opciones
        self._sobre = None
        self._ancho_op = (ancho - 3 - self._x0) // len(opciones)
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", self._mover)
        self.bind("<Leave>", lambda e: self._mover(None))
        self.dibujar()

    def _indice(self, x):
        i = (x - self._x0) // self._ancho_op
        return int(i) if 0 <= i < len(self.opciones) else None

    def _mover(self, evento):
        self._sobre = self._indice(evento.x) if evento else None
        self.dibujar()

    def _click(self, evento):
        i = self._indice(evento.x)
        if i is not None:
            self.valor = self.opciones[i]
            self.dibujar()
            self.accion(self.valor)

    def poner(self, valor):
        self.valor = valor
        self.dibujar()

    def dibujar(self):
        def pintar():
            self.create_image(0, 0, anchor="nw", image=T.caja(self.ancho, self.alto, T.RADIO, T.ELEVADO))
            w = self._ancho_op
            if self.etiqueta:
                self._texto(14, self.alto // 2, self.etiqueta, "texto", T.APAGADO)
            for i, op in enumerate(self.opciones):
                x0 = self._x0 + i * w
                elegido = op == self.valor
                if elegido:
                    self.create_image(x0, 3, anchor="nw", image=T.caja(
                        w, self.alto - 6, T.RADIO - 2, T.ACENTO_FONDO, T.ACENTO))
                elif i == self._sobre:
                    self.create_image(x0, 3, anchor="nw", image=T.caja(
                        w, self.alto - 6, T.RADIO - 2, T.HOVER))
                color = T.TEXTO if elegido or i == self._sobre else T.APAGADO
                self._texto(x0 + w // 2, self.alto // 2, op, "texto_neg" if elegido else "texto",
                            color, "center")
        self._pintar((self.valor, self._sobre), pintar)


class Boton(_Control):
    """Boton plano. 'estilo' = normal | acento."""

    def __init__(self, padre, texto, accion, ancho, alto=36, atajo=""):
        super().__init__(padre, ancho, alto)
        self.texto, self.accion, self.atajo = texto, accion, atajo
        self._sobre = self._apretado = False
        self.bind("<Enter>", lambda e: self._estado(sobre=True))
        self.bind("<Leave>", lambda e: self._estado(sobre=False, apretado=False))
        self.bind("<ButtonPress-1>", lambda e: self._estado(apretado=True))
        self.bind("<ButtonRelease-1>", self._soltar)
        self.dibujar()

    def _estado(self, sobre=None, apretado=None):
        if sobre is not None:
            self._sobre = sobre
        if apretado is not None:
            self._apretado = apretado
        self.dibujar()

    def _soltar(self, evento):
        dentro = 0 <= evento.x < self.ancho and 0 <= evento.y < self.alto
        self._estado(apretado=False)
        if dentro:
            self.accion()

    def dibujar(self):
        def pintar():
            relleno = T.ACENTO_FONDO if self._apretado else T.HOVER if self._sobre else T.ELEVADO
            borde = T.ACENTO if self._apretado else T.LINEA if not self._sobre else T.TENUE
            self.create_image(0, 0, anchor="nw", image=T.caja(
                self.ancho, self.alto, T.RADIO, relleno, borde))
            if self.atajo:
                self._texto(self.ancho // 2 - 14, self.alto // 2, self.texto, "texto", T.TEXTO, "center")
                self._texto(self.ancho - 14, self.alto // 2, self.atajo, "numero_chico", T.TENUE, "e")
            else:
                self._texto(self.ancho // 2, self.alto // 2, self.texto, "texto", T.TEXTO, "center")
        self._pintar((self.texto, self._sobre, self._apretado), pintar)


class BotonGrabar(_Control):
    """Boton de grabacion: en reposo es un boton comun; grabando se pone rojo y muestra el tiempo."""

    def __init__(self, padre, texto, accion, ancho, alto=40, atajo=""):
        super().__init__(padre, ancho, alto)
        self.texto, self.accion, self.atajo = texto, accion, atajo
        self.grabando = ""          # "" o el tiempo transcurrido
        self._sobre = False
        self.bind("<Enter>", lambda e: self._poner_sobre(True))
        self.bind("<Leave>", lambda e: self._poner_sobre(False))
        self.bind("<ButtonRelease-1>", lambda e: self.accion())
        self.dibujar()

    def _poner_sobre(self, sobre):
        self._sobre = sobre
        self.dibujar()

    def poner(self, grabando):
        self.grabando = grabando
        self.dibujar()

    def dibujar(self):
        def pintar():
            if self.grabando:
                self.create_image(0, 0, anchor="nw", image=T.caja(
                    self.ancho, self.alto, T.RADIO, "#3a1c20", T.MAL))
                self.create_image(14, self.alto // 2 - 4, anchor="nw", image=T.punto(8, T.MAL))
                self._texto(30, self.alto // 2, f"Parar  {self.grabando}", "numero", T.TEXTO)
            else:
                self.create_image(0, 0, anchor="nw", image=T.caja(
                    self.ancho, self.alto, T.RADIO, T.HOVER if self._sobre else T.ELEVADO,
                    T.TENUE if self._sobre else T.LINEA))
                self._texto(14, self.alto // 2, self.texto, "texto", T.TEXTO)
                self._texto(self.ancho - 14, self.alto // 2, self.atajo, "numero_chico", T.TENUE, "e")
        self._pintar((self.grabando, self._sobre), pintar)


class Ajuste(_Control):
    """Fila 'etiqueta  valor  [-] [+]'."""

    def __init__(self, padre, etiqueta, valor, accion, ancho=T.ANCHO_UTIL, alto=40):
        super().__init__(padre, ancho, alto)
        self.etiqueta, self.valor, self.accion = etiqueta, valor, accion
        self._sobre = None
        self._lado = 34
        self.bind("<Button-1>", self._click)
        self.bind("<Motion>", lambda e: self._poner_sobre(self._cual(e.x, e.y)))
        self.bind("<Leave>", lambda e: self._poner_sobre(None))
        self.dibujar()

    def _x_boton(self, i):          # i=0 menos, i=1 mas
        return self.ancho - 8 - self._lado * (2 - i) - 6 * (1 - i)

    def _cual(self, x, y):
        for i in (0, 1):
            if self._x_boton(i) <= x < self._x_boton(i) + self._lado:
                return i
        return None

    def _poner_sobre(self, i):
        self._sobre = i
        self.dibujar()

    def _click(self, evento):
        i = self._cual(evento.x, evento.y)
        if i is not None:
            self.accion(-1 if i == 0 else 1)

    def poner(self, valor):
        self.valor = valor
        self.dibujar()

    def dibujar(self):
        def pintar():
            self.create_image(0, 0, anchor="nw", image=T.caja(self.ancho, self.alto, T.RADIO, T.ELEVADO))
            self._texto(14, self.alto // 2, self.etiqueta, "texto", T.APAGADO)
            self._texto(self._x_boton(0) - 14, self.alto // 2, self.valor, "numero", T.TEXTO, "e")
            y = (self.alto - 28) // 2
            for i, signo in enumerate(("−", "+")):
                x = self._x_boton(i)
                self.create_image(x, y, anchor="nw", image=T.caja(
                    self._lado, 28, 6, T.HOVER if self._sobre == i else T.PANEL, T.LINEA))
                self._texto(x + self._lado // 2, y + 13, signo, "boton",
                            T.TEXTO if self._sobre == i else T.APAGADO, "center")
        self._pintar((self.valor, self._sobre), pintar)


class Interruptor(_Control):
    """Interruptor con nombre; `estado` (color) pone un punto junto al nombre."""

    def __init__(self, padre, texto, valor, accion, ancho, alto=40, atajo=""):
        super().__init__(padre, ancho, alto)
        self.texto, self.valor, self.accion, self.atajo = texto, valor, accion, atajo
        self.estado = None
        self.bind("<Button-1>", lambda e: self.accion())
        self.dibujar()

    def poner(self, valor, estado=None):
        self.valor, self.estado = valor, estado
        self.dibujar()

    def dibujar(self):
        def pintar():
            self.create_image(0, 0, anchor="nw", image=T.caja(self.ancho, self.alto, T.RADIO, T.ELEVADO))
            self._texto(14, self.alto // 2, self.texto, "texto", T.TEXTO)
            if self.estado:
                self.create_image(14 + T.F["texto"].measure(self.texto) + 10, self.alto // 2 - 4,
                                  anchor="nw", image=T.punto(8, self.estado))
            w, h = 38, 22
            x, y = self.ancho - 14 - w, (self.alto - h) // 2
            self.create_image(x, y, anchor="nw", image=T.caja(
                w, h, h // 2, T.ACENTO_FONDO if self.valor else T.PISTA, T.ACENTO if self.valor else None))
            d = h - 8
            kx = x + w - 4 - d if self.valor else x + 4
            self.create_image(kx, y + 4, anchor="nw",
                              image=T.punto(d, T.ACENTO if self.valor else T.APAGADO))
        self._pintar((self.valor, self.estado), pintar)


class FilaCanal(_Control):
    """Canal: atajo, nombre, frecuencia, barra de senal y dB."""

    def __init__(self, padre, indice, accion, ancho=T.ANCHO_UTIL, alto=30):
        super().__init__(padre, ancho, alto)
        self.indice, self.accion = indice, accion
        self._sobre = False
        self._datos = ("", 0, None, False)
        self.bind("<Button-1>", lambda e: self.accion(self.indice))
        self.bind("<Enter>", lambda e: self._cambiar_sobre(True))
        self.bind("<Leave>", lambda e: self._cambiar_sobre(False))

    def _cambiar_sobre(self, sobre):
        self._sobre = sobre
        self.dibujar()

    def poner(self, nombre, mhz, db, elegido):
        self._datos = (nombre, mhz, db, elegido)
        self.dibujar()

    def dibujar(self):
        nombre, mhz, db, elegido = self._datos
        hay = db is not None and db >= HAY_SENAL

        def pintar():
            if elegido:
                self.create_image(0, 0, anchor="nw", image=T.caja(
                    self.ancho, self.alto, T.RADIO, T.ACENTO_FONDO, T.ACENTO))
            elif self._sobre:
                self.create_image(0, 0, anchor="nw", image=T.caja(self.ancho, self.alto, T.RADIO, T.HOVER))
            cy = self.alto // 2
            self._texto(13, cy, str(self.indice + 1), "numero_chico", T.TENUE)
            self._texto(34, cy, nombre, "canal", T.TEXTO)
            self._texto(72, cy, str(mhz), "numero", T.APAGADO if not elegido else T.TEXTO)
            x0, x1 = 128, self.ancho - 58
            largo = x1 - x0
            self.create_image(x0, cy - 3, anchor="nw", image=T.caja(largo, 6, 3, "#33415c" if elegido else T.PISTA))
            if db is None:
                self._texto(self.ancho - 14, cy, "–", "numero", T.TENUE, "e")
                return
            lleno = int(max(0, min(db, RANGO_DB)) / RANGO_DB * largo)
            if lleno >= 6:
                self.create_image(x0, cy - 3, anchor="nw",
                                  image=T.caja(lleno, 6, 3, T.BIEN if hay else T.TENUE))
            xm = x0 + int(HAY_SENAL / RANGO_DB * largo)       # marca del umbral de senal
            self.create_line(xm, cy - 6, xm, cy + 6, fill=T.APAGADO, width=1)
            self._texto(self.ancho - 14, cy, f"{max(db, 0):.0f} dB", "numero",
                        T.BIEN if hay else T.APAGADO, "e")
        self._pintar((self._datos, self._sobre), pintar)


class Frecuencia(_Control):
    """Frecuencia sintonizada en grande, con el nombre del canal si lo tiene."""

    def __init__(self, padre, ancho=T.ANCHO_UTIL, alto=76):
        super().__init__(padre, ancho, alto)
        self.configure(cursor="")
        self.poner(0, "")

    def poner(self, mhz, canal):
        def pintar():
            self._texto(0, 12, "Sintonizado", "etiqueta", T.APAGADO)
            if canal:
                self.create_image(self.ancho - 54, 0, anchor="nw",
                                  image=T.caja(54, 24, 12, T.ACENTO_FONDO, T.ACENTO))
                self._texto(self.ancho - 27, 12, canal, "canal", T.ACENTO, "center")
            num = self.create_text(0, 52, text=str(mhz), font=T.F["frecuencia"], fill=T.TEXTO, anchor="w")
            self._texto(self.bbox(num)[2] + 8, 64, "MHz", "unidad", T.APAGADO)
        self._pintar((mhz, canal), pintar)
