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


def generar(norma, segundos=0.2, ruido=0.0):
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
    fase = 2 * np.pi * np.cumsum(ire * 40e3 - 1.7e6) / FS
    iq = np.empty(2 * len(t))
    iq[::2], iq[1::2] = 60 * np.cos(fase), 60 * np.sin(fase)
    if ruido:
        iq += np.random.default_rng(1).normal(0, 60 * ruido, len(iq))
    return np.clip(np.round(iq), -127, 127).astype(np.int8)
