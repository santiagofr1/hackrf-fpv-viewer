/* Fuente de muestras IQ: el HackRF, o un archivo grabado para probar sin radio. */
#ifndef RADIO_H
#define RADIO_H

#include <stddef.h>
#include <stdint.h>

#define BYTES_POR_SEGUNDO 32000000  /* 16 MS/s, 2 bytes por muestra */

/* archivo == NULL usa el HackRF. rapido lee el archivo una sola vez, sin esperas. */
int radio_abrir(const char *archivo, int rapido, double mhz, int lna, int vga);
void radio_cerrar(void);
void radio_sintonizar(double mhz);
void radio_ganancia(int lna, int vga);
/* Lee n bytes. Devuelve 1 si los hay, 0 si todavia no, -1 si se termino o fallo.
 * pos: posicion absoluta del primer byte; cambia a saltos si hubo que tirar datos. */
int radio_leer(uint8_t *destino, size_t n, uint64_t *pos);
/* Bytes recibidos hasta ahora (para saber cuando llegan datos post-sintonia). */
uint64_t radio_recibidos(void);
const char *radio_error(void);

#endif
