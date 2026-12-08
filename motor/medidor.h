/* Intensidad de cada canal, sin cortar el video: cada tanto salta a un canal,
 * mide unos milisegundos y vuelve. */
#ifndef MEDIDOR_H
#define MEDIDOR_H

#include <stddef.h>
#include <stdint.h>

#define MAX_CANALES 16

typedef enum {
    MEDIDOR_VIDEO,      /* el bloque es del canal elegido: decodificar */
    MEDIDOR_OCUPADO,    /* el bloque es de la medicion o del salto: ignorar */
    MEDIDOR_VOLVIO      /* primer bloque de vuelta: reiniciar el demodulador */
} UsoBloque;

void medidor_canales(const double *mhz, int n);
void medidor_sintonizado(double mhz);
/* Con pausa no salta a otros canales (la grabacion de IQ necesita el canal fijo). */
void medidor_pausar(int pausa);
/* Avisa que salio un campo de video (con video se mide menos seguido). */
void medidor_campo(uint64_t pos);
/* 1 si salio un campo de video en el ultimo segundo. */
int medidor_con_video(uint64_t pos);
UsoBloque medidor_bloque(const uint8_t *iq, size_t n, uint64_t pos);
/* Si hay una ronda nueva completa copia canales y dB sobre el ruido y devuelve n. */
int medidor_resultado(double *mhz, float *db);

#endif
