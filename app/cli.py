"""Modo sin ventana: mismas funciones que el visor, para pruebas y uso remoto. No usa tkinter."""
import sys
import time
from pathlib import Path

from PIL import Image

from .grabacion import mp4 as G
from .nucleo.canales import BANDAS
from .nucleo import escaner as detector
from .nucleo.motor import Motor

ESPERA_VIDEO = 10       # segundos para que aparezca video antes de rendirse
HAY_SENAL = 10          # dB sobre el ruido para marcar un canal con senal (como en la ventana)


def _avisar(texto):
    print(texto, file=sys.stderr)


def _esperar(condicion, limite, motor):
    """Espera hasta que condicion() sea verdadera. Devuelve False si vence o falla el motor."""
    fin = time.monotonic() + limite
    while time.monotonic() < fin:
        if condicion():
            return True
        if motor.error:
            return False
        time.sleep(0.02)
    return False


def _esperar_video(motor):
    if not _esperar(lambda: motor.cuadros > 0, ESPERA_VIDEO, motor):
        _avisar(motor.error or "Sin video: no se recibió ninguna imagen")
        return False
    return True


def medir(a, cfg, motor):
    bandas = list(BANDAS) if (a.banda or "").lower() == "todas" else [(a.banda or cfg["banda"]).upper()]
    if any(b not in BANDAS for b in bandas):
        _avisar(f"Banda desconocida: {a.banda} (usar R, A, B, E, F o todas)")
        return 2
    print(f"{'Canal':<6}{'MHz':>6}{'dB':>8}  Señal")
    for banda in bandas:
        motor.niveles.clear()
        motor.orden("canales", *BANDAS[banda])
        if not _esperar(lambda: len(motor.niveles) >= len(set(BANDAS[banda])), 30, motor):
            _avisar(motor.error or "No se pudieron medir los canales")
            return 1
        for i, mhz in enumerate(BANDAS[banda], 1):
            db = motor.niveles[mhz]
            print(f"{banda}{i:<5}{mhz:>6}{max(db, 0):>8.1f}  {'sí' if db >= HAY_SENAL else '-'}")
    return 0


def calidad(a, cfg, motor):
    print(f"{'t (s)':>6}{'Enganche %':>12}{'Líneas %':>10}{'SNR (dB)':>10}{'Perdidos':>10}{'Ruido':>8}{'AFC (kHz)':>11}")
    inicio, visto = time.monotonic(), None
    while time.monotonic() - inicio < a.cantidad and not motor.error:
        q = motor.calidad
        if q is not None and q is not visto:
            visto = q
            snr = f"{q[2]:.1f}" if q[2] is not None else "-"
            afc = f"{round(motor.afc[1] / 1000):+d}" if motor.afc[0] else "apagado"
            ruido = ("nada", "suave", "fuerte")[q[4]]
            print(f"{time.monotonic() - inicio:>6.1f}{q[0]:>12}{q[1]:>10}{snr:>10}{q[3]:>10}{ruido:>8}{afc:>11}")
        time.sleep(0.02)
    if motor.error:
        _avisar(motor.error)
        return 1
    return 0


def video(a, cfg, motor):
    if not G.hay_ffmpeg():
        _avisar(G.FALTA_FFMPEG)
        return 3
    if not _esperar_video(motor):
        return 1
    g = G.GrabadorVideo(a.salida or cfg["carpeta_grabaciones"] or G.carpeta_por_defecto(), cfg["crf"])
    motor.al_cuadro.append(g.agregar)
    try:
        ruta = g.iniciar(motor.cuadro[0])
    except OSError as e:
        _avisar(str(e))
        return 3
    time.sleep(a.cantidad)
    g.detener()
    g.esperar()
    if g.error:
        _avisar(f"Error al grabar: {g.error}")
        return 1
    print(f"{ruta}  ({g.escritos} cuadros, {g.descartados} descartados)")
    return 0


def iq(a, cfg, motor):
    ruta = G.nombre(a.salida or cfg["carpeta_grabaciones"] or G.carpeta_por_defecto(), ".sigmf-data")
    motor.grabar_iq(str(ruta))
    if not _esperar(lambda: motor.grabacion[0] != 0, 5, motor):
        _avisar(motor.error or "El motor no empezó a grabar")
        return 1
    if motor.grabacion[0] == 2:
        _avisar(motor.grabacion[3])
        return 1
    time.sleep(a.cantidad)
    motor.grabar_iq()
    if not _esperar(lambda: motor.grabacion[0] == 0, 10, motor):
        _avisar("El motor no terminó de escribir")
        return 1
    bytes_, descartados = motor.grabacion[1], motor.grabacion[2]
    print(f"{ruta}  ({G.tamano_texto(bytes_)}, {bytes_ / 32e6:.1f} s, {descartados} bloques descartados)")
    return 0


def fotos(a, cfg, motor):
    carpeta = Path(a.salida or Path(__file__).resolve().parent.parent / "capturas")
    carpeta.mkdir(parents=True, exist_ok=True)
    cuadros = []
    motor.al_cuadro.append(lambda c: len(cuadros) < int(a.cantidad) and cuadros.append(c))
    if not _esperar(lambda: len(cuadros) >= int(a.cantidad), ESPERA_VIDEO + a.cantidad / 25, motor):
        _avisar(motor.error or "Sin video: no se recibieron cuadros suficientes")
        return 1
    base = time.strftime("fpv_%Y%m%d_%H%M%S")
    for i, (norma, ancho, alto, rgb) in enumerate(cuadros):
        destino = carpeta / f"{base}_{i + 1:03d}.png"
        Image.frombuffer("RGB", (ancho, alto), rgb, "raw", "RGB", 0, 1).resize(
            (960, 720), Image.BILINEAR).save(destino)
        print(destino)
    return 0


def audio(a, cfg, motor):
    """Guarda -n segundos del audio de la subportadora en un WAV (mono, 16 bits, 48 kHz)."""
    import wave
    trozos, senal = [], []
    motor.al_audio.append(lambda s, pcm: (trozos.append(pcm), senal.append(s)))
    if not _esperar(lambda: len(trozos) > 0, ESPERA_VIDEO, motor):
        _avisar(motor.error or "Sin audio: el motor no mandó nada")
        return 1
    n0 = len(trozos)
    _esperar(lambda: False, a.cantidad, motor)
    datos = b"".join(trozos[n0 - 1:])
    destino = Path(a.salida) if a.salida and a.salida.endswith(".wav") else \
        G.nombre(a.salida or cfg["carpeta_grabaciones"] or G.carpeta_por_defecto(), ".wav")
    destino.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(destino), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes(datos)
    con = 100 * sum(senal[n0 - 1:]) / max(len(senal[n0 - 1:]), 1)
    print(f"{destino}  ({len(datos) / 96000:.1f} s, subportadora {a.subportadora} MHz detectada "
          f"el {con:.0f} % del tiempo)")
    return 0


def escanear(a, cfg, motor):
    """Escanea la banda una vez y lista las senales de video encontradas."""
    if not _esperar(lambda: motor.cuadros > 0 or motor.calidad is not None, ESPERA_VIDEO, motor):
        _avisar(motor.error or "El motor no responde")
        return 1
    antes = motor.barridos
    motor.escanear()
    if not _esperar(lambda: motor.barridos > antes, 15, motor):
        _avisar(motor.error or "El escaneo no terminó")
        return 1
    if motor.barrido_listo is None:
        _avisar("El escaneo se cortó o no se pudo hacer (¿se está grabando IQ?)")
        return 1
    _, senales = detector.analizar(motor.barrido_listo)
    print(f"{'#':<3}{'MHz':>8}{'dB s/ruido':>12}{'Ancho MHz':>11}  Canal")
    for i, s in enumerate(senales, 1):
        print(f"{i:<3}{s.mhz:>8.1f}{s.db:>12.1f}{s.ancho:>11.1f}  {s.canal or '-'}")
    if not senales:
        print("No se encontró ninguna señal de video")
    return 0


ACCIONES = {"medir": medir, "calidad": calidad, "video": video, "iq": iq, "fotos": fotos, "escanear": escanear,
            "audio": audio}


def correr(a, cfg, argumentos):
    """Arranca el motor, hace la accion pedida y devuelve el codigo de salida."""
    motor = Motor(argumentos)
    if cfg["norma"] != "Auto":
        motor.orden("norma", cfg["norma"].lower())
    try:
        if a.sin_ventana in ("video", "fotos") and not _esperar_video(motor):
            return 1
        return ACCIONES[a.sin_ventana](a, cfg, motor)
    except KeyboardInterrupt:
        return 130
    finally:
        motor.cerrar()
