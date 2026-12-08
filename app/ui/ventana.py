"""Ventana principal: video grande a la izquierda, panel de control a la derecha."""
import shutil
import time
import tkinter as tk
from pathlib import Path

from PIL import Image

from ..nucleo import ajustes as cfg_ajustes
from ..grabacion import mp4 as G
from . import tema as T
from ..nucleo.canales import BANDAS, banda_de
from .escaneo import SIN_VIDEO_AUTO, Escaneo
from .espectro import PanelEspectro
from .video import BarraEstado, VistaVideo
from .widgets import Ajuste, Boton, BotonGrabar, FilaCanal, Frecuencia, Interruptor, Segmentado

CAPTURAS = Path(__file__).resolve().parent.parent.parent / "capturas"
SIN_VIDEO = "Sin video"
ESPACIO_MINIMO_IQ = 2_000_000_000   # bytes libres para empezar a grabar IQ (32 MB/s)

class Ventana(Escaneo):
    def __init__(self, motor, cfg, con_archivo=False, guardar=True):
        """cfg: ajustes (ver ajustes.py). Con un archivo de IQ no se recuerda la frecuencia."""
        self.motor = motor
        self.cfg = cfg
        self.con_archivo = con_archivo
        self.recordar = guardar
        self.mhz, self.lna, self.vga = cfg["freq"], cfg["lna"], cfg["vga"]
        self.color = cfg["color"]
        self.banda = cfg["banda"]
        self.carpeta = Path(cfg["carpeta_grabaciones"] or G.carpeta_por_defecto())
        self.video_grab = G.GrabadorVideo(self.carpeta, cfg["crf"])
        self._grab_video_ruta = None
        self._iq_ruta = None
        self._iq_visto = motor.grabacion
        motor.al_cuadro.append(self.video_grab.agregar)
        self.norma_actual = ""
        self.ultimo_cuadro = 0.0
        self.fps = 0
        self.aviso, self.aviso_hasta = "", 0.0
        self._cuenta = (time.time(), 0)
        self._niveles_vistos = {}
        self._hay_video = None
        self.afc = cfg["afc"]
        self.panel_visible = cfg["espectro"]
        self.escaneando = False
        self._esc_desde = 0.0
        self._esc_aviso = (0, 0)
        self._proximo_auto = time.time() + SIN_VIDEO_AUTO
        self._sin_video_desde = time.time()
        self._espectros_vistos = 0
        self._barridos_vistos = 0

        self.tk = tk.Tk()
        self.tk.title("Visor FPV")
        self.tk.configure(bg=T.FONDO)
        T.cargar_fuentes()
        self._geometria()
        self._armar()
        self._sin_video()
        self._pedir_canales()
        self._actualizar_cabecera()
        if cfg["norma"] != "Auto":
            self.motor.orden("norma", cfg["norma"].lower())
        if not self.color:
            self.motor.orden("color", 0)
        self.motor.orden("afc", int(self.afc))
        self.motor.orden("espectro", int(self.panel_visible))
        self.tk.bind("<Key>", self._tecla)

    # --- armado ---------------------------------------------------------

    def _geometria(self):
        ancho = min(1360, self.tk.winfo_screenwidth() - 80)
        alto = min(900, self.tk.winfo_screenheight() - 100)
        self.tk.geometry(f"{ancho}x{alto}+40+30")
        self.tk.minsize(960, 800)

    def _armar(self):
        panel = tk.Frame(self.tk, bg=T.PANEL, width=T.ANCHO_PANEL)
        panel.pack(side="right", fill="y")
        panel.pack_propagate(False)
        tk.Frame(self.tk, bg=T.LINEA, width=1).pack(side="right", fill="y")

        izquierda = tk.Frame(self.tk, bg=T.FONDO)
        izquierda.pack(side="left", fill="both", expand=True)
        self.estado = BarraEstado(izquierda)
        self.estado.pack(side="bottom", fill="x")
        self.panel_espectro = PanelEspectro(izquierda, self._tocar_senal, self._escanear, lambda m: None)
        self.panel_espectro.poner_sintonizado(self.mhz, self.banda)
        if self.panel_visible:
            self.panel_espectro.pack(side="bottom", fill="x")
        self.video = VistaVideo(izquierda)
        self.video.pack(side="top", fill="both", expand=True)

        interior = tk.Frame(panel, bg=T.PANEL)
        interior.pack(fill="both", expand=True, padx=T.MARGEN, pady=(16, 10))

        self.cabecera = Frecuencia(interior)
        self.cabecera.pack(anchor="w")

        self._etiqueta(interior, "Banda", 16)
        self.selector_banda = Segmentado(interior, list(BANDAS), self.banda, self._cambiar_banda)
        self.selector_banda.pack(anchor="w")

        self._etiqueta(interior, "Canales", 16)
        self.filas = []
        for i in range(8):
            fila = FilaCanal(interior, i, self._canal)
            fila.pack(anchor="w", pady=1)
            self.filas.append(fila)

        self._etiqueta(interior, "Formato de video", 16)
        self.selector_norma = Segmentado(
            interior, list(cfg_ajustes.NORMAS), self.cfg["norma"], self._cambiar_norma)
        self.selector_norma.pack(anchor="w")

        self.ajuste_frec = Ajuste(interior, "Sintonía fina", "1 MHz", self._fina)
        self.ajuste_frec.pack(anchor="w", pady=(16, 0))
        self.ajuste_gan = Ajuste(interior, "Ganancia VGA", f"{self.vga} dB", self._ganancia)
        self.ajuste_gan.pack(anchor="w", pady=(6, 0))

        fila = tk.Frame(interior, bg=T.PANEL)
        fila.pack(anchor="w", pady=(6, 0))
        medio = (T.ANCHO_UTIL - 6) // 2
        self.interruptor_color = Interruptor(fila, "Color", self.color, self._alternar_color, medio, 40)
        self.interruptor_color.pack(side="left")
        Boton(fila, "Captura", self._capturar, medio, 40, atajo="S").pack(side="left", padx=(6, 0))

        fila = tk.Frame(interior, bg=T.PANEL)
        fila.pack(anchor="w", pady=(6, 0))
        self.boton_video = BotonGrabar(fila, "Grabar video", self._alternar_video, medio, 40, "R")
        self.boton_video.pack(side="left")
        self.boton_iq = BotonGrabar(fila, "Grabar IQ", self._alternar_iq, medio, 40, "I")
        self.boton_iq.pack(side="left", padx=(6, 0))

        fila = tk.Frame(interior, bg=T.PANEL)
        fila.pack(anchor="w", pady=(6, 0))
        self.interruptor_afc = Interruptor(fila, "AFC", self.afc, self._alternar_afc, medio, 40)
        self.interruptor_afc.pack(side="left")
        self.interruptor_espectro = Interruptor(fila, "Espectro", self.panel_visible,
                                                self._alternar_panel, medio, 40)
        self.interruptor_espectro.pack(side="left", padx=(6, 0))

    def _etiqueta(self, padre, texto, arriba):
        tk.Label(padre, text=texto, bg=T.PANEL, fg=T.APAGADO, font=T.F["etiqueta"],
                 anchor="w").pack(anchor="w", pady=(arriba, 6))

    # --- acciones -------------------------------------------------------

    def _guardar(self):
        if not self.recordar:
            return
        self.cfg.update(freq=self.mhz, banda=self.banda, lna=self.lna, vga=self.vga,
                        color=self.color, norma=self.selector_norma.valor, afc=self.afc,
                        espectro=self.panel_visible)
        cfg_ajustes.guardar(self.cfg, conservar=("freq", "banda") if self.con_archivo else ())

    def _cambiar_norma(self, valor):
        self.motor.orden("norma", valor.lower())
        self._guardar()

    def _cambiar_banda(self, banda):
        self.banda = banda
        self.panel_espectro.poner_sintonizado(self.mhz, self.banda)
        self._pedir_canales()
        self._guardar()

    def _pedir_canales(self):
        self.motor.orden("canales", *BANDAS[self.banda])
        self._dibujar_canales()

    def _canal(self, i):
        self.sintonizar(BANDAS[self.banda][i])

    def sintonizar(self, mhz):
        self.mhz = mhz
        self.motor.orden("frec", mhz)
        self.motor.cuadro = None
        self.ultimo_cuadro = 0.0
        self._proximo_auto = max(self._proximo_auto, time.time() + 2 * SIN_VIDEO_AUTO)
        self.panel_espectro.poner_sintonizado(mhz, self.banda)
        self._sin_video()
        self._dibujar_canales()
        self._actualizar_cabecera()
        self._guardar()

    def _fina(self, paso):
        self.sintonizar(self.mhz + paso)

    def _ganancia(self, paso):
        self.vga = min(max(self.vga + 4 * paso, 0), 62)
        self.motor.orden("ganancia", self.lna, self.vga)
        self.ajuste_gan.poner(f"{self.vga} dB")
        self._guardar()

    def _alternar_color(self):
        self.color = not self.color
        self.motor.orden("color", int(self.color))
        self.interruptor_color.poner(self.color)
        self._guardar()

    def _capturar(self):
        imagen = self.video.fuente
        if imagen is None:
            self._avisar("No hay video para guardar")
            return
        CAPTURAS.mkdir(exist_ok=True)
        destino = CAPTURAS / time.strftime("fpv_%Y%m%d_%H%M%S.png")
        imagen.resize((960, 720), Image.BILINEAR).save(destino)
        print("guardada", destino)
        self._avisar(f"Captura guardada: {destino.name}")

    def _alternar_video(self):
        g = self.video_grab
        if g.activo:
            g.detener()
            return
        if not G.hay_ffmpeg():
            self._avisar(G.FALTA_FFMPEG, 8)
        elif not self.norma_actual or time.time() - self.ultimo_cuadro > 1:
            self._avisar("No hay video para grabar")
        else:
            try:
                self._grab_video_ruta = g.iniciar(self.norma_actual)
            except OSError as e:
                self._avisar(str(e), 8)

    def _alternar_iq(self):
        if self.motor.grabacion[0] == 1:
            self.motor.grabar_iq()
            return
        self.carpeta.mkdir(parents=True, exist_ok=True)
        if shutil.disk_usage(self.carpeta).free < ESPACIO_MINIMO_IQ:
            self._avisar("Poco espacio en disco para grabar IQ (32 MB/s)", 8)
            return
        self._iq_ruta = G.nombre(self.carpeta, ".sigmf-data")
        self.motor.grabar_iq(str(self._iq_ruta))

    def _avisar(self, texto, segundos=3):
        self.aviso, self.aviso_hasta = texto, time.time() + segundos

    def _tecla(self, evento):
        k = evento.keysym
        if k == "q":
            self.tk.destroy()
        elif k == "c":
            self._alternar_color()
        elif k == "s":
            self._capturar()
        elif k == "r":
            self._alternar_video()
        elif k == "i":
            self._alternar_iq()
        elif k == "e":
            self._escanear()
        elif k == "a":
            self._alternar_afc()
        elif k == "p":
            self._alternar_panel()
        elif len(k) == 1 and k in "12345678":
            self._canal(int(k) - 1)
        elif k in ("Left", "Right"):
            self._fina(1 if k == "Right" else -1)
        elif k in ("Up", "Down"):
            self._ganancia(1 if k == "Up" else -1)

    # --- dibujo ---------------------------------------------------------

    def _sin_video(self):
        if self.escaneando:
            hechos, total = self.motor.barrido_avance
            avance = f"  ({hechos} de {total})" if total else ""
            self.video.vaciar("Escaneando la banda", f"El video se interrumpe unos segundos{avance}")
        else:
            self.video.vaciar(SIN_VIDEO, f"Esperando señal en {self.mhz} MHz")

    def _actualizar_cabecera(self):
        canales = BANDAS[self.banda]
        nombre = f"{self.banda}{canales.index(self.mhz) + 1}" if self.mhz in canales else ""
        if not nombre:
            nombre = next((f"{b}{c.index(self.mhz) + 1}" for b, c in BANDAS.items() if self.mhz in c), "")
        self.cabecera.poner(self.mhz, nombre)

    def _dibujar_canales(self):
        for i, fila in enumerate(self.filas):
            mhz = BANDAS[self.banda][i]
            fila.poner(f"{self.banda}{i + 1}", mhz, self.motor.niveles.get(mhz), mhz == self.mhz)

    def _grabaciones(self):
        """Textos de las grabaciones en curso y actualiza los botones."""
        textos = []
        g = self.video_grab
        tiempo = G.tiempo_texto(g.segundos) if g.activo else ""
        self.boton_video.poner(tiempo)
        if tiempo:
            textos.append(f"Video {tiempo}")
        estado, bytes_, descartados, _ = self.motor.grabacion
        tiempo = G.tiempo_texto(bytes_ / 32e6) if estado == 1 else ""
        self.boton_iq.poner(tiempo)
        if tiempo:
            extra = f"  ({descartados} cortes)" if descartados else ""
            textos.append(f"IQ {tiempo}  {G.tamano_texto(bytes_)}{extra}")
        return tuple(textos)

    def _novedades_grabacion(self):
        """Avisos al terminar o fallar una grabacion."""
        g = self.video_grab
        if self._grab_video_ruta and g.terminado:
            self._avisar(f"Error al grabar: {g.error}" if g.error
                         else f"Video guardado: {self._grab_video_ruta.name}", 5)
            self._grab_video_ruta = None
        grab = self.motor.grabacion
        if grab is not self._iq_visto:      # llego un informe nuevo del motor
            if grab[0] == 2:
                self._avisar(grab[3] or "Error al grabar IQ", 8)
            elif grab[0] == 0 and self._iq_visto[0] == 1 and self._iq_ruta:
                self._avisar(f"IQ guardado: {self._iq_ruta.name}", 5)
            self._iq_visto = grab

    def _datos_estado(self, hay_video):
        nivel = self.motor.nivel
        grabando = self._grabaciones()
        return dict(
            error=self.motor.error,
            aviso=self.aviso if time.time() < self.aviso_hasta else "",
            video=hay_video, norma=self.norma_actual, fps=self.fps,
            nivel=nivel[0] if nivel else None, satura=bool(nivel and nivel[1]),
            lna=self.lna, vga=self.vga,
            afc=(self.afc, round(self.motor.afc[1] / 1000)),
            calidad=self.motor.calidad, grabando=grabando,
            grab_error=self.motor.grabacion[3] if self.motor.grabacion[0] == 2 else "")

    def _tick(self):
        ahora = time.time()
        cuadro, self.motor.cuadro = self.motor.cuadro, None
        if cuadro:
            self.norma_actual, ancho, alto, rgb = cuadro
            self.video.mostrar(Image.frombuffer("RGB", (ancho, alto), rgb, "raw", "RGB", 0, 1))
            self.ultimo_cuadro = ahora
        hay_video = ahora - self.ultimo_cuadro < 1
        if not hay_video and self._hay_video is not False:
            self._sin_video()
        if hay_video:
            self._sin_video_desde = ahora
        self._hay_video = hay_video
        if self.motor.espectros != self._espectros_vistos:
            self._espectros_vistos = self.motor.espectros
            if self.panel_visible and self.motor.espectro:
                self.panel_espectro.mostrar_vivo(*self.motor.espectro)
        self._novedades_escaneo(ahora)
        if self.motor.niveles != self._niveles_vistos:
            self._niveles_vistos = dict(self.motor.niveles)
            self._dibujar_canales()
        desde, cuantos = self._cuenta
        if ahora - desde >= 1:
            self.fps = round((self.motor.cuadros - cuantos) / (ahora - desde))
            self._cuenta = (ahora, self.motor.cuadros)
        self._novedades_grabacion()
        self.estado.actualizar(self._datos_estado(hay_video))
        self.tk.after(3, self._tick)

    def correr(self):
        self.tk.after(10, self._tick)
        self.tk.mainloop()
        self.video_grab.detener()
        self.motor.grabar_iq()
        self.video_grab.esperar(15)
