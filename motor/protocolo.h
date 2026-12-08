/* Comunicacion con la interfaz.
 * Entrada (stdin), una orden por linea:
 *   frec MHZ | ganancia LNA VGA | norma auto|pal|ntsc | color 0|1
 *   canales MHZ... | salir
 * Salida (stdout): [tipo:1 byte][largo:uint32][datos]
 *   'V' video:   norma u8, ancho u16, alto u16, pixeles RGB
 *   'N' niveles: cantidad u8, y por canal MHz float32, dB float32
 *   'E' estado:  nivel float32, satura u8
 *   'X' error:   texto */
#ifndef PROTOCOLO_H
#define PROTOCOLO_H

#include <stdint.h>

#include "medidor.h"

typedef struct {
    double mhz;
    int lna, vga;
    int norma;          /* TipoNorma */
    int color;
    double canales[MAX_CANALES];
    int n_canales;
} Ajustes;

#define CAMBIO_FREC 1
#define CAMBIO_GANANCIA 2
#define CAMBIO_CANALES 4
#define CAMBIO_SALIR 8

/* Lee las ordenes pendientes sin bloquear y devuelve que cambio. */
int protocolo_ordenes(Ajustes *a);
void protocolo_video(int norma, int ancho, int alto, const uint8_t *rgb);
void protocolo_niveles(const double *mhz, const float *db, int n);
void protocolo_estado(float nivel, int satura);
void protocolo_error(const char *texto);

#endif
