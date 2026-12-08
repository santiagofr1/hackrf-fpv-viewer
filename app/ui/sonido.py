"""Parte de la ventana que maneja el audio: siempre prendido, sin controles. El motor busca la
subportadora (6.5, 6.0 o 5.5 MHz) y, si no hay ninguna, no se reproduce nada."""
from ..nucleo.audio import Reproductor


class Sonido:
    """Mezcla para Ventana: usa sus atributos (motor, video_grab, _avisar...)."""

    def _iniciar_sonido(self, subportadora="auto"):
        self.subport = subportadora
        self.reproductor = Reproductor()
        self.motor.al_audio.append(self._al_audio)

    def _pedir_audio(self):
        """Prende el audio del motor y el reproductor. Sin reproductor avisa y sigue sin sonido."""
        if not self.reproductor.iniciar():
            self._avisar(self.reproductor.error, 6)
        self.motor.orden("subportadora", self.subport)
        self.motor.orden("audio", 1)

    def _al_audio(self, senal, pcm):
        """Desde el hilo lector del motor: al parlante (solo con subportadora, si no no suena
        nada) y a la grabacion de video."""
        if senal:
            self.reproductor.escribir(pcm)
        self.video_grab.agregar_audio(senal, pcm)

    def _novedades_audio(self):
        """Si el reproductor se cierra a mitad de camino, avisa una sola vez."""
        if self.reproductor.error and not self.reproductor.activo and not self._aviso_audio:
            self._aviso_audio = True
            self._avisar(self.reproductor.error, 6)
