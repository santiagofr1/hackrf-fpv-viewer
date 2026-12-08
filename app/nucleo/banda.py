"""Banda en vivo: junta lo ultimo que se midio en cada frecuencia (la ventana sintonizada, los
canales que mide el medidor sin cortar el video y los escaneos completos) y arma las filas de la
cascada de la banda. Python puro, sin senales grandes."""
import math

from .escaner import PASO_MHZ, armar_perfil

DESDE, HASTA = 5620.0, 5960.0   # la banda que se muestra
PERCENTIL = 0.10                # el ruido es este percentil de lo medido (la banda es casi todo ruido)
MARGEN_DB = 3.0                 # el ruido queda este poco sobre el fondo de la escala
RANGO_DB = 38.0                 # el tope de la escala esta a este rango sobre el fondo (con el margen)
OLVIDO_S = 20.0                 # en tanto tiempo lo medido se apaga hasta el factor de abajo
OLVIDO_MIN = 0.6                # lo viejo conserva este tanto de lo que sobresale del ruido
SIN_DATO = -150.0               # el perfil de escaner.armar_perfil marca con -200 lo que no cubrio
MIN_PUNTOS = 40                 # menos que esto medido no alcanza para estimar el ruido


def percentil(valores, p):
    """Valor en la posicion p (0-1) del orden ascendente; None si no hay valores."""
    v = sorted(valores)
    return v[min(len(v) - 1, int(p * len(v)))] if v else None


def niveles(valores, piso, margen=MARGEN_DB, rango=RANGO_DB):
    """Valores 0-255 de la paleta para dB absolutos: el ruido (piso) queda oscuro y el tope de la
    escala esta `rango - margen` dB sobre el. Lo que no se midio (-inf) queda en 0."""
    return bytes(int(max(0.0, min(255.0, (v - piso + margen) / rango * 255))) for v in valores)


class BandaViva:
    def __init__(self, desde=DESDE, hasta=HASTA):
        self.desde, self.hasta = desde, hasta
        self.n = int(round((hasta - desde) / PASO_MHZ))
        self.db = [None] * self.n       # ultimo dB medido en cada punto (None: nunca medido)
        self.t = [0.0] * self.n         # cuando se midio
        self.piso = None                # ruido suavizado entre filas

    def _colocar(self, f0, perfil, ahora):
        i0 = int(round((f0 - self.desde) / PASO_MHZ))
        for k, v in enumerate(perfil):
            j = i0 + k
            if 0 <= j < self.n and v > SIN_DATO:
                self.db[j] = v
                self.t[j] = ahora

    def poner_salto(self, centro, bins, ahora):
        """Espectro de 1024 bins alrededor de `centro` (ventana en vivo o canal del medidor)."""
        f0, perfil = armar_perfil([(centro, bins)])
        self._colocar(f0, perfil, ahora)

    def poner_perfil(self, f0, perfil, ahora):
        """Perfil de un escaneo completo (ver escaner.armar_perfil)."""
        self._colocar(f0, perfil, ahora)

    def fila(self, ahora):
        """Fila actual: ([dB por punto, -inf si nunca se midio], piso) o None si casi no hay datos.
        Lo viejo se apaga un poco: solo lo que sobresale del ruido, que sigue siendo ruido."""
        medidos = [v for v in self.db if v is not None]
        if len(medidos) < MIN_PUNTOS:
            return None
        piso = percentil(medidos, PERCENTIL)
        self.piso = piso if self.piso is None else self.piso + 0.15 * (piso - self.piso)
        p = self.piso
        sal = []
        for v, t in zip(self.db, self.t):
            if v is None:
                sal.append(-math.inf)
                continue
            k = 1 - (1 - OLVIDO_MIN) * min(1.0, max(0.0, ahora - t) / OLVIDO_S)
            sal.append(p + (v - p) * k if v > p else v)
        return sal, p
