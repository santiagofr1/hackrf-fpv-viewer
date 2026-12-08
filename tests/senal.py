"""Genera senal FPV sintetica (barras de color moduladas en FM) para probar sin radio."""
import numpy as np

FS = 16_000_000
BARRAS = [(.75, .75, .75), (.75, .75, 0), (0, .75, .75), (0, .75, 0),
          (.75, 0, .75), (.75, 0, 0), (0, 0, .75), (0, 0, 0)]
NORMAS = {
    #        linea (us),        subportadora, medias lineas/campo, pulsos, sync IRE
    "PAL": (1e6 / 15625.0, 4_433_619, 625, 5, -42.9),
    "NTSC": (1e6 / 15734.26, 3_579_545, 525, 6, -40.0),
}


def fase_video(norma, segundos=0.2):
    """Fase (rad) de una portadora modulada en FM con barras de color, a 16 MS/s."""
    linea, fsc, por_campo, pulsos, sync = NORMAS[norma]
    pal = norma == "PAL"
    t = np.arange(int(segundos * FS)) / FS * 1e6            # us
    media = (t // (linea / 2)).astype(int)
    en_media = t - media * (linea / 2)
    en_campo = media % por_campo
    en_linea = t % linea
    n_linea = (t // linea).astype(int)

    ancho_activo = (10.5, 62.4) if pal else (9.4, 62.0)
    barra = np.clip((en_linea - ancho_activo[0]) / (ancho_activo[1] - ancho_activo[0]) * 8,
                    0, 7).astype(int)
    r, g, b = np.array(BARRAS)[barra].T
    y = 0.299 * r + 0.587 * g + 0.114 * b
    u, v = 0.492 * (b - y), 0.877 * (r - y)

    wt = 2 * np.pi * fsc * t * 1e-6
    s = np.where(n_linea % 2 == 0, 1.0, -1.0) if pal else 1.0
    visible = (en_linea >= ancho_activo[0]) & (en_linea < ancho_activo[1]) & (en_campo >= 36)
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

    # Excursion medida en el VTX real: sync en -3.4 MHz, blanco cerca de +2.3 MHz
    return 2 * np.pi * np.cumsum(ire * 40e3 - 1.7e6) / FS


def _a_int8(z):
    iq = np.empty(2 * len(z))
    iq[::2], iq[1::2] = z.real, z.imag
    return np.clip(np.round(iq), -127, 127).astype(np.int8)


def generar(norma, segundos=0.2, ruido=0.0, desvio=0.0):
    """Senal IQ int8. desvio: Hz que la portadora esta corrida del centro sintonizado."""
    fase = fase_video(norma, segundos)
    if desvio:
        fase = fase + 2 * np.pi * desvio * np.arange(len(fase)) / FS
    iq = _a_int8(60 * np.exp(1j * fase))
    if ruido:
        iq = np.clip(np.round(iq + np.random.default_rng(1).normal(0, 60 * ruido, len(iq))),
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
