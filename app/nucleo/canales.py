"""Tabla de canales FPV de 5.8 GHz (MHz)."""

BANDAS = {
    "R": [5658, 5695, 5732, 5769, 5806, 5843, 5880, 5917],
    "A": [5865, 5845, 5825, 5805, 5785, 5765, 5745, 5725],
    "B": [5733, 5752, 5771, 5790, 5809, 5828, 5847, 5866],
    "E": [5705, 5685, 5665, 5645, 5885, 5905, 5925, 5945],
    "F": [5740, 5760, 5780, 5800, 5820, 5840, 5860, 5880],
}


def banda_de(mhz):
    return next((b for b, canales in BANDAS.items() if mhz in canales), "R")


def nombres(mhz):
    """Nombres de los canales (R1, A3...) que caen en esa frecuencia."""
    return [f"{b}{c.index(mhz) + 1}" for b, c in BANDAS.items() if mhz in c]


def canal_cercano(mhz, tolerancia=3.0):
    """Nombre del canal estandar mas cercano a mhz si esta a menos de `tolerancia` MHz, o ''."""
    mejor = min(((abs(f - mhz), f) for c in BANDAS.values() for f in c), default=None)
    return (nombres(mejor[1]) or [""])[0] if mejor and mejor[0] <= tolerancia else ""
