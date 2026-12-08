"""Parte de la ventana que maneja la grabacion de video (mp4, con audio si se detecto subportadora)."""
import time

from ..grabacion import mp4 as G


class Grabar:
    """Mezcla para Ventana: usa sus atributos (motor, video_grab, carpeta, _avisar...)."""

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
                self._grab_video_ruta = g.iniciar(self.norma_actual, con_audio=True)
            except OSError as e:
                self._avisar(str(e), 8)

    def _grabaciones(self):
        """Textos de las grabaciones en curso y actualiza el boton."""
        textos = []
        g = self.video_grab
        tiempo = G.tiempo_texto(g.segundos) if g.activo else ""
        self.boton_video.poner(tiempo)
        if tiempo:
            textos.append(f"Video {tiempo}")
        return tuple(textos)

    def _novedades_grabacion(self):
        """Avisos al terminar o fallar una grabacion."""
        g = self.video_grab
        if self._grab_video_ruta and g.terminado:
            self._avisar(f"Error al grabar: {g.error}" if g.error
                         else f"Video guardado sin audio: {g.audio_error}" if g.audio_error
                         else f"Video guardado: {self._grab_video_ruta.name}", 5)
            self._grab_video_ruta = None
