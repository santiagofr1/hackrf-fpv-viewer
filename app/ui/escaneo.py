"""Parte de la ventana que maneja el escaneo automatico de la banda y la cascada de la banda."""
import time

from ..nucleo import escaner
from ..nucleo.canales import BANDAS, banda_de

SIN_VIDEO_AUTO = 4          # segundos sin video antes de escanear la banda solo
ESCANEO_AUTO = 3.5          # segundos entre escaneos automaticos mientras no haya video
ESCANEO_MAX = 12            # si un escaneo no termina en tanto, se da por perdido


class Escaneo:
    """Mezcla para Ventana: usa sus atributos (motor, panel_espectro, escaneando...)."""

    def _tocar_senal(self, mhz):
        """Se eligio una senal de la lista del escaneo: se sintoniza (a 1 MHz; el AFC afina)."""
        self.sintonizar(int(round(mhz)))
        self.banda = banda_de(self.mhz) if self.mhz in sum(BANDAS.values(), []) else self.banda
        self.selector_banda.poner(self.banda)
        self._pedir_canales()

    def _escanear(self, auto=False):
        """Escanea toda la banda (unos 0.5 a 1 s). Solo se llama sin video: el motor lo rechaza si hay."""
        if self.escaneando:
            return
        self.escaneando = True
        self._esc_desde = time.time()
        self._barridos_vistos = self.motor.barridos
        self.motor.escanear(auto)

    def _novedades_escaneo(self, ahora):
        """Avance y resultado del escaneo; escaneo automatico cuando no hay video."""
        if self.escaneando:
            if self.motor.barridos != self._barridos_vistos or ahora - self._esc_desde > ESCANEO_MAX:
                self._terminar_escaneo()
        elif (not self._hay_video and ahora - self._sin_video_desde >= SIN_VIDEO_AUTO
              and ahora >= self._proximo_auto):
            self._proximo_auto = ahora + ESCANEO_AUTO
            self._escanear(auto=True)

    def _terminar_escaneo(self):
        self.escaneando = False
        saltos = self.motor.barrido_listo if self.motor.barridos != self._barridos_vistos else None
        self._barridos_vistos = self.motor.barridos
        if saltos:
            perfil, senales = escaner.analizar(saltos)
            self.panel_espectro.poner_barrido(perfil, senales)
        self.ultimo_cuadro = 0.0 if self._hay_video is False else self.ultimo_cuadro
        self._hay_video = None          # que _tick vuelva a decidir que se muestra
