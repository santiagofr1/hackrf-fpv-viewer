"""Colores, medidas y tipografias de la interfaz (tema oscuro tipo instrumento)."""
import tkinter.font as tkfont
from functools import lru_cache

from PIL import Image, ImageColor, ImageDraw, ImageTk

# Superficies, de mas hundida a mas elevada
FONDO = "#0a0c0f"       # alrededor del video
PANEL = "#12151a"
ELEVADO = "#1a1e25"
HOVER = "#232834"
LINEA = "#262b34"
PISTA = "#272d37"       # fondo de las barras

# Texto
TEXTO = "#e8ebf0"
APAGADO = "#9aa3b2"     # texto secundario (7:1 sobre PANEL)
TENUE = "#6e7889"       # solo para pistas visuales (atajos de teclado)

# Color con significado
ACENTO = "#6ea8ff"      # lo elegido / lo que se puede tocar
ACENTO_FONDO = "#1f2a3d"
BIEN = "#3fd68a"        # hay senal / video enganchado
AVISO = "#f2b44a"
MAL = "#ff6a6a"         # satura / error / sin video

# Medidas
ANCHO_PANEL = 340
MARGEN = 20
ANCHO_UTIL = ANCHO_PANEL - 2 * MARGEN
RADIO = 8

F = {}  # fuentes, se llenan con cargar_fuentes() cuando ya existe la ventana


def _elegir(disponibles, candidatas, por_defecto):
    return next((f for f in candidatas if f in disponibles), por_defecto)


def cargar_fuentes():
    ok = set(tkfont.families())
    sans = _elegir(ok, ["Inter", "Ubuntu", "Noto Sans", "DejaVu Sans", "Liberation Sans"], "Helvetica")
    mono = _elegir(ok, ["JetBrains Mono", "DejaVu Sans Mono", "Liberation Mono", "Ubuntu Mono"], "Courier")

    def f(familia, px, peso="normal"):
        return tkfont.Font(family=familia, size=-px, weight=peso)

    F.update(
        frecuencia=f(mono, 50, "bold"),
        unidad=f(sans, 16),
        canal=f(sans, 14, "bold"),
        numero=f(mono, 14),
        numero_chico=f(mono, 12),
        texto=f(sans, 14),
        texto_neg=f(sans, 14, "bold"),
        etiqueta=f(sans, 12, "bold"),
        chico=f(sans, 12),
        vacio=f(sans, 26, "bold"),
        vacio_sub=f(sans, 15),
        boton=f(sans, 20),
    )


@lru_cache(maxsize=None)
def caja(ancho, alto, radio, relleno, borde=None, grosor=1):
    """Rectangulo redondeado suavizado (se dibuja 4 veces mas grande y se reduce)."""
    k = 4
    base = ImageColor.getrgb(borde or relleno) + (0,)
    imagen = Image.new("RGBA", (ancho * k, alto * k), base)
    ImageDraw.Draw(imagen).rounded_rectangle(
        (0, 0, ancho * k - 1, alto * k - 1), radio * k, fill=relleno,
        outline=borde, width=grosor * k if borde else 0)
    return ImageTk.PhotoImage(imagen.resize((ancho, alto), Image.LANCZOS))


def punto(diametro, color):
    return caja(diametro, diametro, diametro // 2, color)
