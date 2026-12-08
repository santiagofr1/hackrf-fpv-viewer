"""Ajustes que se recuerdan entre sesiones: ~/.config/hackrf-fpv-viewer/ajustes.json."""
import json
import os
from pathlib import Path

NORMAS = ("Auto", "PAL", "NTSC")
BANDAS = ("R", "A", "B", "E", "F")
DEINT = ("Campo", "Bob", "Cuadro")          # ver motor/dsp/cuadro.h: el indice es el modo del motor
RUIDOS = ("Nada", "Suave", "Fuerte")
SUBPORTADORAS = ("6.5", "6.0", "5.5")       # MHz sobre la portadora de video

# valor por defecto de cada ajuste; el tipo del defecto sirve para validar lo guardado
POR_DEFECTO = {
    "freq": 5658,               # MHz
    "banda": "R",
    "norma": "Auto",
    "lna": 32,
    "vga": 22,
    "color": True,
    "afc": True,                # corregir solo el corrimiento de frecuencia del VTX
    "espectro": True,           # mostrar el panel de espectro
    "deint": "Campo",           # Campo (menor latencia) | Bob | Cuadro (tejido con movimiento)
    "ruido": "Nada",            # reduccion de ruido temporal: Nada | Suave | Fuerte
    "deenfasis": False,         # desenfasis de video (para VTX con preenfasis)
    "audio": False,             # audio de la subportadora, silenciado de fabrica
    "subportadora": "6.5",
    "carpeta_grabaciones": "",  # vacio: grabaciones/ junto al programa
    "crf": 20,                  # calidad del mp4 (x264): menor = mejor y mas grande
}

OPCIONES = {"deint": DEINT, "ruido": RUIDOS, "subportadora": SUBPORTADORAS}
RANGOS = {"freq": (4000, 7000), "lna": (0, 40), "vga": (0, 62), "crf": (0, 51)}


def ruta():
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "hackrf-fpv-viewer" / "ajustes.json"


def _valido(clave, valor):
    """Devuelve el valor si sirve para esa clave, o None."""
    defecto = POR_DEFECTO[clave]
    if clave == "norma":
        return valor if valor in NORMAS else None
    if clave == "banda":
        return valor if valor in BANDAS else None
    if clave in OPCIONES:
        return valor if valor in OPCIONES[clave] else None
    if isinstance(defecto, bool):
        return valor if isinstance(valor, bool) else None
    if isinstance(defecto, int):
        if isinstance(valor, bool) or not isinstance(valor, (int, float)):
            return None
        valor = int(valor)
        bajo, alto = RANGOS[clave]
        return valor if bajo <= valor <= alto else None
    return valor if isinstance(valor, str) else None


def cargar(archivo=None):
    """Lee los ajustes. Si el archivo falta o esta roto, o un valor no sirve, usa el de fabrica."""
    ajustes = dict(POR_DEFECTO)
    try:
        crudo = json.loads(Path(archivo or ruta()).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ajustes
    if isinstance(crudo, dict):
        for clave in POR_DEFECTO:
            valor = _valido(clave, crudo.get(clave))
            if valor is not None:
                ajustes[clave] = valor
    return ajustes


def guardar(ajustes, archivo=None, conservar=()):
    """Escribe de forma atómica (archivo temporal y reemplazo). Si no se puede, sigue sin avisar.
    Las claves en `conservar` mantienen el valor que ya estaba guardado."""
    destino = Path(archivo or ruta())
    datos = {k: ajustes[k] for k in POR_DEFECTO if k in ajustes}
    if conservar:
        previos = cargar(destino)
        datos.update({k: previos[k] for k in conservar})
    try:
        destino.parent.mkdir(parents=True, exist_ok=True)
        temporal = destino.with_suffix(".tmp")
        temporal.write_text(json.dumps(datos, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        os.replace(temporal, destino)
    except OSError:
        pass
