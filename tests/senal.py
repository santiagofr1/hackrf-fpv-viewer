"""Genera senal FPV sintetica (barras de color moduladas en FM) para probar sin radio."""
import numpy as np

FS = 20_000_000
BARRAS = [(.75, .75, .75), (.75, .75, 0), (0, .75, .75), (0, .75, 0),
          (.75, 0, .75), (.75, 0, 0), (0, 0, .75), (0, 0, 0)]
NORMAS = {
    #        linea (us),        subportadora, medias lineas/campo, pulsos, sync IRE
    "PAL": (1e6 / 15625.0, 4_433_619, 625, 5, -42.9),
    "NTSC": (1e6 / 15734.26, 3_579_545, 525, 6, -40.0),
}


SALTO = {"PAL": 20, "NTSC": 16}     # lineas de borrado que salta el decodificador (ver norma.h)
ALTO = {"PAL": 288, "NTSC": 240}


def escena_rayas(fila, x, campo):
    """Lineas finas de 1 fila cada 8 (en filas 0 y 3: una de cada campo) sobre gris."""
    g = np.where((fila % 8 == 0) | (fila % 8 == 3), 0.9, 0.25)
    return g, g, g


def escena_filas(fila, x, campo):
    """Filas pares claras, impares oscuras: el campo de arriba blanco y el de abajo negro."""
    g = np.where(fila % 2 == 0, 0.9, 0.1)
    return g, g, g


def escena_movil(fila, x, campo):
    """Caja clara de 128 px que se corre 24 px por campo sobre fondo oscuro con una raya fija."""
    px = x * 640
    x0 = 80 + 24 * (campo % 14)
    caja = (px >= x0) & (px < x0 + 128) & (fila >= 160) & (fila < 400)
    g = np.where(caja, 0.9, 0.2)
    g = np.where((fila >= 60) & (fila < 62), 0.6, g)
    return g, g, g


def preenfatizar(ire):
    """Preenfasis de video: la inversa del desenfasis del motor (polo en 2 MHz, cero en 1 MHz)."""
    f = np.fft.rfftfreq(len(ire), 1 / FS)
    return np.fft.irfft(np.fft.rfft(ire) * (1 + 1j * f / 1e6) / (1 + 1j * f / 2e6), len(ire))


def fase_video(norma, segundos=0.2, escena=None, audio=None, preenfasis=False):
    """Fase (rad) de una portadora modulada en FM con barras de color, a 20 MS/s.
    escena(fila, x, campo) -> (r, g, b): imagen del cuadro entero (fila 0 = arriba, x de 0 a 1,
    el campo de arriba pone las filas pares), cada campo en su instante (campo = n de campo).
    audio = (subportadora Hz, amplitud IRE, tono Hz, desvio Hz): audio FM sumado al compuesto.
    preenfasis: el video sale preenfatizado, como en algunos VTX (se deshace con -e)."""
    linea, fsc, por_campo, pulsos, sync = NORMAS[norma]
    pal = norma == "PAL"
    t = np.arange(int(segundos * FS)) / FS * 1e6            # us
    media = (t // (linea / 2)).astype(int)
    en_media = t - media * (linea / 2)
    en_campo = media % por_campo
    en_linea = t % linea
    n_linea = (t // linea).astype(int)

    ancho_activo = (10.5, 62.4) if pal else (9.4, 62.0)
    x_pos = (en_linea - ancho_activo[0]) / (ancho_activo[1] - ancho_activo[0])
    barra = np.clip(x_pos * 8, 0, 7).astype(int)
    r, g, b = np.array(BARRAS)[barra].T
    en_imagen = None
    if escena is not None:
        campo = (media // por_campo).astype(int)
        primera = np.floor(campo * por_campo / 2) + SALTO[norma]    # los pulsos largos abren el campo
        k = n_linea - primera
        arriba = campo % 2 == 1                 # pulsos largos a media linea de la grilla
        fila = 2 * k + np.where(arriba, 0, 1)
        r, g, b = escena(fila, np.clip(x_pos, 0, 0.9999), campo)
        en_imagen = (k >= 0) & (k < ALTO[norma])
    y = 0.299 * r + 0.587 * g + 0.114 * b
    u, v = 0.492 * (b - y), 0.877 * (r - y)

    wt = 2 * np.pi * fsc * t * 1e-6
    s = np.where(n_linea % 2 == 0, 1.0, -1.0) if pal else 1.0
    visible = (en_linea >= ancho_activo[0]) & (en_linea < ancho_activo[1]) & (en_campo >= 36)
    if en_imagen is not None:
        visible &= en_imagen
    ire = np.where(visible, 100 * (y + u * np.sin(wt) + s * v * np.cos(wt)), 0.0)

    arranque = (media % 2 == 0) & (en_campo >= 3 * pulsos - 1)  # lineas normales
    burst = arranque & (en_linea >= 5.4) & (en_linea < 8.1)
    if pal:
        ire[burst] = 21.4 / np.sqrt(2) * (-np.sin(wt) + s * np.cos(wt))[burst]
    else:
        ire[burst] = -20 * np.sin(wt)[burst]
    ire[arranque & (en_linea < 4.7)] = sync

    largo = en_campo < pulsos                                   # sync vertical
    igualador = ((en_campo >= pulsos) & (en_campo < 2 * pulsos)) | (en_campo >= por_campo - pulsos)
    ire[largo] = np.where(en_media[largo] < linea / 2 - 4.7, sync, 0)
    ire[igualador] = np.where(en_media[igualador] < 2.35, sync, 0)

    if preenfasis:
        ire = preenfatizar(ire)
    if audio:
        fsub, amp, tono, desvio = audio
        ire = ire + amp * np.sin(2 * np.pi * fsub * t * 1e-6 + desvio / tono * np.sin(2 * np.pi * tono * t * 1e-6))
    # Excursion medida en el VTX real: sync en -3.4 MHz, blanco cerca de +2.3 MHz
    return 2 * np.pi * np.cumsum(ire * 40e3 - 1.7e6) / FS


def _a_int8(z):
    iq = np.empty(2 * len(z))
    iq[::2], iq[1::2] = z.real, z.imag
    return np.clip(np.round(iq), -127, 127).astype(np.int8)


def generar(norma, segundos=0.2, ruido=0.0, desvio=0.0, escena=None, audio=None, semilla=1,
            preenfasis=False):
    """Senal IQ int8. desvio: Hz que la portadora esta corrida del centro sintonizado."""
    fase = fase_video(norma, segundos, escena, audio, preenfasis)
    if desvio:
        fase = fase + 2 * np.pi * desvio * np.arange(len(fase)) / FS
    iq = _a_int8(60 * np.exp(1j * fase))
    if ruido:
        iq = np.clip(np.round(iq + np.random.default_rng(semilla).normal(0, 60 * ruido, len(iq))),
                     -127, 127).astype(np.int8)
    return iq


def banda(centro, portadoras, segundos=0.05, ruido=4.0, continua=6, semilla=1):
    """Lo que ve el HackRF sintonizado en `centro` (MHz) con varias portadoras en la banda.
    portadoras: [(MHz, 'video' | 'cw', amplitud)]. Agrega ruido y la espiga de continua."""
    n = int(segundos * FS)
    t = np.arange(n) / FS
    base = fase_video("PAL", segundos)
    rng = np.random.default_rng(semilla)
    z = np.zeros(n, complex)
    for mhz, tipo, amp in portadoras:
        f = (mhz - centro) * 1e6
        if abs(f) > FS / 2:          # fuera de la ventana: la radio no la ve
            continue
        fase = base + 2 * np.pi * f * t if tipo == "video" else 2 * np.pi * f * t + 1.0
        z += amp * np.exp(1j * fase)
    z += rng.normal(0, ruido, n) + 1j * rng.normal(0, ruido, n) + continua * (1 + 1j)
    return _a_int8(z)
