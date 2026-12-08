/* Espectro de potencia de la ventana sintonizada (+-8 MHz): FFT radix-2 de 1024 puntos,
 * ventana de Hann, promedio de varios segmentos. Sin dependencias. */
#ifndef ESPECTRO_H
#define ESPECTRO_H

#include <stdint.h>

#define ESP_N 1024                  /* puntos de la FFT = bins del espectro */

typedef struct {
    float acum[ESP_N];              /* suma de potencias */
    int cuenta;                     /* segmentos sumados */
    unsigned giro;                  /* semilla del desfase de cada segmento */
} Espectro;

/* FFT en el lugar de ESP_N puntos complejos (re, im separados). */
void espectro_fft(float *re, float *im);
void espectro_reiniciar(Espectro *e);
/* Suma el segmento de ESP_N muestras IQ (int8 intercaladas) que empieza en iq.
 * Le saca la media (la espiga de continua del HackRF) antes de la ventana. */
void espectro_segmento(Espectro *e, const int8_t *iq);
/* Suma un segmento de un bloque de n muestras, en un lugar al azar: asi no se
 * ve siempre la misma parte de la linea de video (que se repite cada 1024 muestras). */
void espectro_bloque(Espectro *e, const int8_t *iq, int n);
/* Promedio en dB respecto de plena escala (0 dB = tono de amplitud 128), con el
 * bin 0 en -FS/2 y el bin ESP_N/2 en la frecuencia sintonizada. Reinicia la suma. */
void espectro_db(Espectro *e, float *db);

#endif
