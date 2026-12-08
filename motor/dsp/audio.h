/* Audio FM en una subportadora (6.5, 6.0 o 5.5 MHz) del video demodulado: pasabanda,
 * demodulacion FM, desenfasis (50/75 us), 48 kHz, PCM de 16 bits mono. */
#ifndef AUDIO_H
#define AUDIO_H

#include <stdint.h>

#define AUDIO_FS 48000
#define AUDIO_MAX 128           /* muestras PCM por bloque de BLOQUE_MAX muestras IQ, como mucho */

typedef struct Audio Audio;

Audio *audio_crear(void);
/* Prende o apaga el audio y elige la subportadora (se redondea a un multiplo de 0.5 MHz).
 * Apagado no cuesta nada: audio_procesar no hace nada. */
void audio_configurar(Audio *a, int activo, double mhz);
/* tau del desenfasis: 75 us (NTSC) o 50 us (PAL) */
void audio_desenfasis(Audio *a, double us);
/* Procesa n muestras de video demodulado (n multiplo de 32) y deja el PCM en pcm. Devuelve
 * cuantas muestras PCM salieron; *portadora = 1 si el squelch detecta la subportadora. Sin
 * ella el PCM sale en silencio. */
int audio_procesar(Audio *a, const float *v, int n, int16_t *pcm, int *portadora);
int audio_activo(const Audio *a);

#endif
