"""Reproduccion de capturas IQ: acepta el .bin crudo o un par SigMF (.sigmf-data / .sigmf-meta)."""
import json
from pathlib import Path

FS = 20_000_000


class ErrorCaptura(Exception):
    pass


def resolver(archivo):
    """-> (ruta de los datos IQ, frecuencia central en MHz o None)."""
    ruta = Path(archivo)
    if ruta.suffix == ".sigmf-meta":
        datos, meta = ruta.with_suffix(".sigmf-data"), ruta
    elif ruta.suffix == ".sigmf-data":
        datos, meta = ruta, ruta.with_suffix(".sigmf-meta")
    else:
        datos, meta = ruta, None
    if not datos.is_file():
        raise ErrorCaptura(f"{datos} does not exist")
    if not meta or not meta.is_file():
        return datos, None
    try:
        info = json.loads(meta.read_text(encoding="utf-8"))
        glob = info["global"]
    except (OSError, ValueError, KeyError, TypeError):
        raise ErrorCaptura(f"{meta.name} is not a valid SigMF file")
    tipo = glob.get("core:datatype")
    if tipo != "ci8":
        raise ErrorCaptura(f"Format {tipo} is not supported: ci8 (int8 IQ) is required")
    tasa = glob.get("core:sample_rate")
    if tasa != FS:
        raise ErrorCaptura(f"The capture is {tasa} samples/s: {FS} is required")
    try:
        mhz = round(info["captures"][0]["core:frequency"] / 1e6)
    except (KeyError, IndexError, TypeError):
        mhz = None
    return datos, mhz
