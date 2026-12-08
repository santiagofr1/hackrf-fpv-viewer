"""Zona de video (escalada en 4:3 y centrada) y barra de estado inferior."""
import tkinter as tk

from PIL import Image, ImageTk

from . import tema as T

RELACION = (4, 3)
SEPARACION = 20     # espacio entre el video y los bordes


class VistaVideo(tk.Canvas):
    def __init__(self, padre):
        super().__init__(padre, bg=T.FONDO, bd=0, highlightthickness=0, takefocus=0,
                         width=640, height=480)
        self.tam = (960, 720)
        self.origen = (0, 0)
        self.fuente = None          # ultimo cuadro sin escalar
        self.foto = None
        self.marco = self.create_rectangle(0, 0, 1, 1, fill="#000000", outline=T.LINEA)
        self.imagen = self.create_image(0, 0, anchor="nw", state="hidden")
        self.titulo = self.create_text(0, 0, font=T.F["vacio"], fill=T.TEXTO)
        self.detalle = self.create_text(0, 0, font=T.F["vacio_sub"], fill=T.APAGADO)
        self.bind("<Configure>", self._ajustar)

    def _ajustar(self, evento):
        ancho = max(evento.width - 2 * SEPARACION, 160)
        alto = max(evento.height - 2 * SEPARACION, 120)
        w = min(ancho, alto * RELACION[0] // RELACION[1]) // 4 * 4
        h = w * RELACION[1] // RELACION[0]
        self.tam = (w, h)
        x, y = (evento.width - w) // 2, (evento.height - h) // 2
        self.origen = (x, y)
        self.coords(self.marco, x - 1, y - 1, x + w, y + h)
        self.coords(self.imagen, x, y)
        self.coords(self.titulo, x + w // 2, y + h // 2 - 14)
        self.coords(self.detalle, x + w // 2, y + h // 2 + 18)
        if self.fuente is not None:
            self.mostrar(self.fuente)

    def mostrar(self, imagen):
        """Dibuja un cuadro (PIL) escalado al area de video."""
        self.fuente = imagen
        escalada = imagen.resize(self.tam, Image.BILINEAR)
        self.foto = ImageTk.PhotoImage(escalada)
        self.itemconfigure(self.imagen, image=self.foto, state="normal")
        self.itemconfigure(self.titulo, state="hidden")
        self.itemconfigure(self.detalle, state="hidden")

    def vaciar(self, titulo, detalle):
        """Sin video: negro con un mensaje."""
        self.fuente = None
        # soltar la imagen del item antes de liberar la foto: si no, Tk falla
        self.itemconfigure(self.imagen, image="", state="hidden")
        self.foto = None
        self.itemconfigure(self.titulo, text=titulo, state="normal")
        self.itemconfigure(self.detalle, text=detalle, state="normal")


class BarraEstado(tk.Canvas):
    """Estado en vivo bajo el video: enganche, norma, fps, nivel, ganancia y avisos."""
    ALTO = 48

    def __init__(self, padre):
        super().__init__(padre, height=self.ALTO, bg=T.PANEL, bd=0, highlightthickness=0, takefocus=0)
        self._firma = None
        self._datos = None
        self.bind("<Configure>", lambda e: self.actualizar(self._datos, forzar=True))

    def actualizar(self, datos, forzar=False):
        """datos = dict(error, aviso, video, norma, fps, nivel, satura, lna, vga)."""
        if datos is None:
            return
        self._datos = datos
        firma = tuple(datos.values())
        if firma == self._firma and not forzar:
            return
        self._firma = firma
        self.delete("all")
        ancho = self.winfo_width()
        cy = self.ALTO // 2
        self.create_line(0, 0, ancho, 0, fill=T.LINEA)

        if datos["error"]:
            self.create_image(20, cy, image=T.punto(10, T.MAL))
            self._t(40, cy, datos["error"], "texto", T.MAL)
            return

        # izquierda: enganche
        if datos["video"]:
            color, texto = T.BIEN, f"{datos['norma']}  {datos['fps']} fps"
        else:
            color, texto = T.MAL, "Sin video"
        self.create_image(20, cy, image=T.punto(10, color))
        self._t(38, cy, texto, "texto_neg", T.TEXTO)

        # derecha, de afuera hacia adentro
        x = ancho - 20
        x = self._par(x, cy, "VGA", str(datos["vga"]))
        x = self._par(x - 28, cy, "LNA", str(datos["lna"]))
        if datos["nivel"] is not None:
            if datos["satura"]:
                w = 190
                self.create_image(x - 28 - w, cy - 13, anchor="nw",
                                  image=T.caja(w, 26, 13, "#3a1c20", T.MAL))
                self._t(x - 28 - w // 2, cy, "SATURA, bajar ganancia", "etiqueta", T.MAL, "center")
            else:
                self._par(x - 28, cy, "Nivel", f"{datos['nivel']:.0f}")
        if datos["aviso"]:
            self._t(ancho // 2, cy, datos["aviso"], "texto", T.APAGADO, "center")

    def _t(self, x, y, texto, fuente, color, ancla="w"):
        return self.create_text(x, y, text=texto, font=T.F[fuente], fill=color, anchor=ancla)

    def _par(self, x_derecha, cy, etiqueta, valor):
        """Dibuja 'etiqueta valor' pegado a x_derecha; devuelve su borde izquierdo."""
        v = self._t(x_derecha, cy, valor, "numero", T.TEXTO, "e")
        izq = self.bbox(v)[0]
        e = self._t(izq - 8, cy, etiqueta, "chico", T.APAGADO, "e")
        return self.bbox(e)[0]
