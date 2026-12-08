/* Fuente de muestras IQ: el HackRF, o un archivo grabado para probar sin radio. */
#ifndef RADIO_H
#define RADIO_H

#include <stddef.h>
#include <stdint.h>

#define BYTES_POR_SEGUNDO 40000000  /* 20 MS/s, 2 bytes por muestra */

/* archivo == NULL usa el HackRF. rapido lee el archivo una sola vez, sin esperas. */
/* amp: el amplificador de entrada de RF del HackRF (unos 11 dB antes del mezclador).
 * corte_mhz: el filtro de IQ del demodulador; el filtro analogico del HackRF se elige para no recortarlo. */
int radio_abrir(const char *archivo, int rapido, double mhz, int lna, int vga, int amp, double corte_mhz);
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
