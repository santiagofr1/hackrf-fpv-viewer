"""Cascada (waterfall) del espectro: una imagen con paleta que se desplaza una fila por espectro.
Se reutiliza la misma imagen y la misma PhotoImage: por cuadro solo se pega una fila."""
from PIL import Image, ImageTk


def _paleta():
    """256 colores: negro azulado -> azul -> verde -> ambar."""
    paradas = [(0.0, (14, 18, 24)), (0.35, (31, 66, 128)), (0.6, (110, 168, 255)),
               (0.8, (63, 214, 138)), (1.0, (242, 180, 74))]
    pal = []
    for i in range(256):
        t = i / 255
        for (t0, c0), (t1, c1) in zip(paradas, paradas[1:]):
            if t <= t1:
                k = (t - t0) / (t1 - t0)
                pal += [round(a + (b - a) * k) for a, b in zip(c0, c1)]
                break
    return pal


PALETA = _paleta()


class Cascada:
    def __init__(self, ancho, alto):
        self.ancho, self.alto = ancho, alto
        self.imagen = Image.new("P", (ancho, alto), 0)
        self.imagen.putpalette(PALETA)
        self.foto = ImageTk.PhotoImage(self.imagen.convert("RGB"))

    def agregar(self, indices, filas=1):
        """indices: bytes de `ancho` valores 0-255 (la fila nueva, arriba), repetida `filas` veces."""
        if self.alto > filas:
            self.imagen.paste(self.imagen.crop((0, 0, self.ancho, self.alto - filas)), (0, filas))
        fila = Image.frombytes("P", (self.ancho, 1), indices)
        for y in range(min(filas, self.alto)):
            self.imagen.paste(fila, (0, y))
        self.foto.paste(self.imagen.convert("RGB"))

    def llenar(self, indices):
        """Pone la misma fila en todo el alto (para mostrar un solo espectro como franja)."""
        fila = Image.frombytes("P", (self.ancho, 1), indices)
        for y in range(self.alto):
            self.imagen.paste(fila, (0, y))
        self.foto.paste(self.imagen.convert("RGB"))

    def vaciar(self):
        self.imagen.paste(0, (0, 0, self.ancho, self.alto))
        self.foto.paste(self.imagen.convert("RGB"))


def columnas(bins, ancho, desde=0, hasta=None):
    """Reduce los bins [desde, hasta) a `ancho` columnas tomando el maximo de cada grupo."""
    hasta = len(bins) if hasta is None else hasta
    n = hasta - desde
    if n <= ancho:      # hay mas columnas que bins: repetir
        return [bins[desde + min(n - 1, i * n // ancho)] for i in range(ancho)]
    return [max(bins[desde + i * n // ancho: desde + (i + 1) * n // ancho]) for i in range(ancho)]
