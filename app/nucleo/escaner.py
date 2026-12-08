"""Escaner de banda: con el espectro de cada salto arma el perfil de potencia de toda la banda y
busca portadoras de video FM (jorobas de 10 MHz o mas; las rayas finas y la espiga de continua
del HackRF no cuentan)."""
import math
from collections import namedtuple

from .canales import canal_cercano

BIN_MHZ = 20.0 / 1024           # un bin del espectro del motor (20 MS/s)
UTIL = 333                      # bins que se usan a cada lado del centro (+-6.5 MHz)
HUECO = 3                       # bins alrededor del centro que se descartan (espiga de continua)
DECIMAR = 4                     # el perfil tiene un punto cada 4 bins (78.125 kHz)
PASO_MHZ = BIN_MHZ * DECIMAR

SUAVIZADO_MHZ = 2.0             # promedio movil antes de buscar picos
MIN_DB = 6.0                    # un pico tiene que sobresalir tanto del ruido
CAIDA_DB = 20.0                 # el ancho se mide a tanto por debajo del pico (o a MIN_DB del ruido)
REPUNTE_DB = 6.0                # si el perfil vuelve a subir tanto, ahi empieza otro pico
MIN_ANCHO_MHZ = 4.0             # mas fino que esto es una raya, no un video
SEPARACION_MHZ = 12.0           # dos picos mas juntos que esto son el mismo
CENTRO_MHZ = 1.2                # el centro de la joroba cae ~1.2 MHz bajo el canal (el borrado esta bajo)
TOLERANCIA_CANAL = 3.0          # MHz para ponerle nombre de canal

Senal = namedtuple("Senal", "mhz db ancho canal")   # db sobre el ruido, ancho en MHz


def armar_perfil(saltos):
    """saltos: [(centro MHz, [dB x 1024])] -> (MHz del primer punto, [dB cada 78.125 kHz]).
    Cada punto sale del salto en cuyo centro esta mas cerca; los bins del centro se
    interpolan."""
    centros = [c for c, _ in saltos]
    f0 = min(centros) - 512 * BIN_MHZ
    n = int(round((max(centros) - min(centros)) / BIN_MHZ)) + 1024
    n -= n % DECIMAR
    pot = [0.0] * n
    dist = [10 ** 9] * n
    for centro, db in saltos:
        base = int(round((centro - f0) / BIN_MHZ)) - 512
        for b in range(512 - UTIL, 512 + UTIL + 1):
            d = abs(b - 512)
            j = base + b
            if d > HUECO and 0 <= j < n and d < dist[j]:
                dist[j] = d
                pot[j] = 10 ** (db[b] / 10)
    ultimo = None                   # relleno de los huecos, en dB
    for j in range(n):
        if dist[j] < 10 ** 9:
            ultimo = j
            continue
        if ultimo is None:
            continue
        s = next((k for k in range(j, min(j + 2 * HUECO + 2, n)) if dist[k] < 10 ** 9), None)
        if s is None:
            continue
        t = (j - ultimo) / (s - ultimo)
        pot[j] = pot[ultimo] ** (1 - t) * pot[s] ** t
        dist[j] = 10 ** 8
    perfil = []
    for i in range(0, n, DECIMAR):
        m = sum(pot[i:i + DECIMAR]) / DECIMAR
        perfil.append(10 * math.log10(m) if m > 0 else -200.0)
    return f0 + (DECIMAR - 1) / 2 * BIN_MHZ, perfil


def _suavizar(db, puntos):
    """Promedio movil de puntos (en potencia), devuelto en dB."""
    acum = [0.0]
    for x in db:
        acum.append(acum[-1] + 10 ** (x / 10))
    medio, n = puntos // 2, len(db)
    sal = []
    for i in range(n):
        a, b = max(0, i - medio), min(n, i + medio + 1)
        sal.append(10 * math.log10((acum[b] - acum[a]) / (b - a) + 1e-30))
    return sal


def _extender(s, i, paso, nivel):
    """Hasta donde llega el pico desde i en esa direccion: mientras no baje del nivel ni
    vuelva a subir (otro pico)."""
    minimo = s[i]
    while 0 <= i + paso < len(s) and s[i + paso] >= nivel and s[i + paso] <= minimo + REPUNTE_DB:
        i += paso
        minimo = min(minimo, s[i])
    return i


def detectar(f0, db, paso=PASO_MHZ):
    """Busca portadoras de video FM en un perfil (db en puntos cada `paso` MHz desde f0).
    Devuelve [Senal] ordenadas de mas a menos fuerte."""
    s = _suavizar(db, max(1, int(SUAVIZADO_MHZ / paso)))
    piso = sorted(s)[len(s) // 5]
    n = len(s)
    picos = [i for i in range(1, n - 1) if s[i] >= s[i - 1] and s[i] > s[i + 1]
             and s[i] - piso >= MIN_DB]
    picos.sort(key=lambda i: -s[i])
    halladas = []
    for i in picos:
        if any(abs(i - j) * paso < SEPARACION_MHZ for j, *_ in halladas):
            continue
        nivel = max(s[i] - CAIDA_DB, piso + MIN_DB)
        izq = _extender(s, i, -1, nivel)
        der = _extender(s, i, 1, nivel)
        ancho = (der - izq + 1) * paso
        if ancho < MIN_ANCHO_MHZ:
            continue
        peso = [10 ** (s[k] / 10) for k in range(izq, der + 1)]
        centro = sum(k * w for k, w in zip(range(izq, der + 1), peso)) / sum(peso)
        halladas.append((i, f0 + centro * paso + CENTRO_MHZ, s[i] - piso, ancho))
    return [Senal(round(mhz, 1), db_, round(ancho, 1), canal_cercano(mhz, TOLERANCIA_CANAL))
            for _, mhz, db_, ancho in halladas]


def analizar(saltos):
    """Todo junto: (perfil, senales) con perfil = (f0, paso, [dB]) para dibujarlo."""
    f0, db = armar_perfil(saltos)
    return (f0, PASO_MHZ, db), detectar(f0, db)
