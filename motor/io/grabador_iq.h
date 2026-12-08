/* Grabacion de IQ crudo (int8 entrelazado, 16 MS/s) con su .sigmf-meta.
 * El bucle del motor solo copia a una cola; un hilo aparte escribe al disco,
 * asi un disco lento nunca frena la radio (si se llena la cola se descartan bloques
 * y la grabacion lo registra como corte). */
#ifndef GRABADOR_IQ_H
#define GRABADOR_IQ_H

#include <stddef.h>
#include <stdint.h>

typedef enum { GRAB_PARADO, GRAB_GRABANDO, GRAB_ERROR } EstadoGrabador;

/* Abre ruta (el .sigmf-data) y empieza. bloquear=1 espera lugar en la cola en vez de descartar
 * (para archivos, donde no hay apuro). Devuelve 0 si falla; el motivo queda en grabador_error(). */
int grabador_iniciar(const char *ruta, double mhz, int bloquear);
/* Copia un bloque IQ a la cola. pos es su posicion absoluta (un salto marca un corte). */
void grabador_bloque(const uint8_t *iq, size_t n, uint64_t pos);
/* Se sintonizo otra frecuencia: desde el primer bloque con pos >= desde cuenta la nueva. */
void grabador_frecuencia(double mhz, uint64_t desde);
/* Termina de escribir, cierra y escribe el .sigmf-meta. */
void grabador_detener(void);
EstadoGrabador grabador_estado(uint64_t *bytes, uint32_t *descartados);
const char *grabador_error(void);

#endif
