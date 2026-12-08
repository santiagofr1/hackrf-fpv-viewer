"""Parte de la ventana que maneja la imagen (cuadro completo, ruido, desenfasis) y el audio."""
import time

from ..nucleo import ajustes as cfg_ajustes
from ..nucleo.audio import Reproductor
from . import tema as T
from .widgets import Interruptor, Segmentado

SIN_AUDIO = 0.5             # segundos sin trozos de audio para dar la senal por perdida


class Imagen:
    """Mezcla para Ventana: usa sus atributos (motor, cfg, tk, video_grab, _avisar, _guardar...)."""

    def _iniciar_imagen(self):
        cfg = self.cfg
        self.deint, self.ruido = cfg["deint"], cfg["ruido"]
        self.deenfasis, self.audio, self.subport = cfg["deenfasis"], cfg["audio"], cfg["subportadora"]
        self.reproductor = Reproductor()
        self._audios_vistos, self._audio_t = 0, 0.0
        self._audio_estado = None
        self.motor.al_audio.append(self._al_audio)

    def _armar_imagen(self, interior, medio):
        """Controles de imagen y audio, en el panel de la derecha."""
        self.selector_deint = Segmentado(interior, list(cfg_ajustes.DEINT), self.deint,
                                         self._cambiar_deint, alto=34, etiqueta="Imagen")
        self.selector_deint.pack(anchor="w", pady=(6, 0))
        self.selector_ruido = Segmentado(interior, list(cfg_ajustes.RUIDOS), self.ruido,
                                         self._cambiar_ruido, alto=34, etiqueta="Ruido")
        self.selector_ruido.pack(anchor="w", pady=(6, 0))
        fila = self._fila(interior)
        self.interruptor_audio = Interruptor(fila, "Audio", self.audio, self._alternar_audio,
                                             medio, 34)
        self.interruptor_audio.pack(side="left")
        self.selector_sub = Segmentado(fila, list(cfg_ajustes.SUBPORTADORAS), self.subport,
                                       self._cambiar_subportadora, ancho=medio, alto=34)
        self.selector_sub.pack(side="left", padx=(6, 0))
        self.interruptor_deen = Interruptor(self._fila(interior), "Desénfasis de video",
                                            self.deenfasis, self._alternar_deenfasis,
                                            T.ANCHO_UTIL, 34)
        self.interruptor_deen.pack(side="left")

    def _pedir_imagen(self):
        """Manda al motor lo que se recuerda de la imagen y el audio."""
        m = self.motor
        m.orden("deint", cfg_ajustes.DEINT.index(self.deint))
        m.orden("ruido", cfg_ajustes.RUIDOS.index(self.ruido))
        m.orden("deenfasis", int(self.deenfasis))
        m.orden("subportadora", self.subport)
        if self.audio:
            self._prender_audio()

    # --- acciones ---------------------------------------------------------

    def _cambiar_deint(self, valor):
        self.deint = valor
        self.selector_deint.poner(valor)
        self.motor.orden("deint", cfg_ajustes.DEINT.index(valor))
        self._guardar()

    def _cambiar_ruido(self, valor):
        self.ruido = valor
        self.selector_ruido.poner(valor)
        self.motor.orden("ruido", cfg_ajustes.RUIDOS.index(valor))
        self._guardar()

    def _siguiente_deint(self):
        opciones = cfg_ajustes.DEINT
        self._cambiar_deint(opciones[(opciones.index(self.deint) + 1) % len(opciones)])

    def _siguiente_ruido(self):
        opciones = cfg_ajustes.RUIDOS
        self._cambiar_ruido(opciones[(opciones.index(self.ruido) + 1) % len(opciones)])

    def _alternar_deenfasis(self):
        self.deenfasis = not self.deenfasis
        self.motor.orden("deenfasis", int(self.deenfasis))
        self.interruptor_deen.poner(self.deenfasis)
        self._guardar()

    def _prender_audio(self):
        if not self.reproductor.iniciar():
            self._avisar(self.reproductor.error, 6)
            self.audio = False
            self.interruptor_audio.poner(False)
            return False
        self.motor.orden("subportadora", self.subport)
        self.motor.orden("audio", 1)
        return True

    def _alternar_audio(self):
        if self.audio:
            self.audio = False
            self.motor.orden("audio", 0)
            self.reproductor.detener()
        else:
            self.audio = True
            self._prender_audio()
        self.interruptor_audio.poner(self.audio)
        self._guardar()

    def _cambiar_subportadora(self, valor):
        self.subport = valor
        self.selector_sub.poner(valor)
        self.motor.orden("subportadora", valor)
        self._guardar()

    def _al_audio(self, senal, pcm):
        """Desde el hilo lector del motor: al parlante y a la grabacion de video."""
        self.reproductor.escribir(pcm)
        self.video_grab.agregar_audio(senal, pcm)

    def _novedades_audio(self, ahora):
        """Punto del interruptor: verde con subportadora, ambar sin ella, nada si esta apagado."""
        if self.audio and self.reproductor.error and not self.reproductor.activo:
            self._avisar(self.reproductor.error, 6)
            self._alternar_audio()
            return
        if self.motor.audios != self._audios_vistos:
            self._audios_vistos, self._audio_t = self.motor.audios, ahora
        estado = None
        if self.audio:
            vivo = ahora - self._audio_t < SIN_AUDIO
            estado = T.BIEN if vivo and self.motor.audio_senal else T.AVISO
        if estado != self._audio_estado:
            self._audio_estado = estado
            self.interruptor_audio.poner(self.audio, estado)
