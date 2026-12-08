"""Parte de la ventana que maneja el escaneo de banda, el AFC y el panel de espectro."""
import time

from ..nucleo import escaner
from ..nucleo.canales import BANDAS, banda_de

SIN_VIDEO_AUTO = 4          # segundos sin video antes de escanear la banda solo
ESCANEO_AUTO = 45           # segundos entre escaneos automaticos
ESCANEO_MAX = 12            # si un escaneo no termina en tanto, se da por perdido


class Escaneo:
    """Mezcla para Ventana: usa sus atributos (motor, panel_espectro, afc, escaneando...)."""

    def _tocar_senal(self, mhz):
        """Se eligio una senal de la lista del escaneo: se sintoniza (a 1 MHz; el AFC afina)."""
        self.sintonizar(int(round(mhz)))
        self.banda = banda_de(self.mhz) if self.mhz in sum(BANDAS.values(), []) else self.banda
        self.selector_banda.poner(self.banda)
        self._pedir_canales()

    def _alternar_afc(self):
        self.afc = not self.afc
        self.motor.orden("afc", int(self.afc))
        self.interruptor_afc.poner(self.afc)
        self._guardar()

    def _alternar_panel(self):
        self.panel_visible = not self.panel_visible
        if self.panel_visible:
            self.panel_espectro.pack(side="bottom", fill="x", before=self.video)
        else:
            self.panel_espectro.pack_forget()
        self.motor.orden("espectro", int(self.panel_visible))
        self.interruptor_espectro.poner(self.panel_visible)
        self._guardar()

    def _escanear(self, auto=False):
        """Escanea toda la banda (unos 0.5 a 1 s). Corta el video mientras dura."""
        if self.escaneando:
            return
        if self.motor.grabacion[0] == 1:
            self._avisar("No se puede escanear mientras se graba IQ", 5)
            return
        if not self.panel_visible:
            self._alternar_panel()
        self.escaneando = True
        self._esc_desde = time.time()
        self._barridos_vistos = self.motor.barridos
        self.motor.escanear(auto)
        self.panel_espectro.poner_progreso((0, 0))
        self._sin_video()

    def _novedades_escaneo(self, ahora):
        """Avance y resultado del escaneo; escaneo automatico cuando no hay video."""
        if self.escaneando:
            hechos, total = self.motor.barrido_avance
            if (hechos, total) != self._esc_aviso:
                self._esc_aviso = (hechos, total)
                self.panel_espectro.poner_progreso((hechos, total) if total else (0, 0))
                self._sin_video()
            if self.motor.barridos != self._barridos_vistos or ahora - self._esc_desde > ESCANEO_MAX:
                self._terminar_escaneo()
        elif (not self._hay_video and ahora - self._sin_video_desde >= SIN_VIDEO_AUTO
              and ahora >= self._proximo_auto and self.motor.grabacion[0] != 1):
            self._proximo_auto = ahora + ESCANEO_AUTO
            self._escanear(auto=True)

    def _terminar_escaneo(self):
        self.escaneando = False
        self._esc_aviso = (0, 0)
        self.panel_espectro.poner_progreso(None)
        saltos = self.motor.barrido_listo if self.motor.barridos != self._barridos_vistos else None
        self._barridos_vistos = self.motor.barridos
        if saltos:
            perfil, senales = escaner.analizar(saltos)
            self.panel_espectro.poner_barrido(perfil, senales)
            self.panel_espectro.poner_modo("banda")
            n = len(senales)
            self._avisar(f"Escaneo listo: {n} señal{'es' if n != 1 else ''}" if n
                         else "Escaneo listo: no se encontró ninguna señal", 5)
        self.ultimo_cuadro = 0.0 if self._hay_video is False else self.ultimo_cuadro
        self._hay_video = None          # que _tick vuelva a decidir que se muestra
        self._sin_video_desde = time.time()
