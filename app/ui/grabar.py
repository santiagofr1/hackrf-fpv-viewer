"""Parte de la ventana que maneja las grabaciones de video (mp4, con audio si esta prendido) e IQ."""
import shutil
import time

from ..grabacion import mp4 as G

ESPACIO_MINIMO_IQ = 2_000_000_000   # bytes libres para empezar a grabar IQ (32 MB/s)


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
                self._grab_video_ruta = g.iniciar(self.norma_actual, con_audio=self.audio)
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
                         else f"Video guardado sin audio: {g.audio_error}" if g.audio_error
                         else f"Video guardado: {self._grab_video_ruta.name}", 5)
            self._grab_video_ruta = None
        grab = self.motor.grabacion
        if grab is not self._iq_visto:      # llego un informe nuevo del motor
            if grab[0] == 2:
                self._avisar(grab[3] or "Error al grabar IQ", 8)
            elif grab[0] == 0 and self._iq_visto[0] == 1 and self._iq_ruta:
                self._avisar(f"IQ guardado: {self._iq_ruta.name}", 5)
            self._iq_visto = grab
