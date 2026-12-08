/* Escaner de banda: salta de a ESC_PASO MHz, mide el espectro de cada salto y lo envia.
 * La deteccion de portadoras la hace la interfaz (app/nucleo/escaner.py) con esos espectros. */
#ifndef ESCANER_H
#define ESCANER_H

#include <stddef.h>
#include <stdint.h>

#include "medidor.h"

#define ESC_INI 5620.0      /* MHz, valores por defecto */
#define ESC_FIN 5960.0
#define ESC_PASO 12.0

int escaner_saltos(double ini, double fin, double paso);
/* Empieza a escanear [ini, fin]; vuelta es la frecuencia a la que regresa al terminar. */
void escaner_iniciar(double ini, double fin, double paso, double vuelta);
/* Corta el escaneo (ya se avisa el final); no vuelve a sintonizar. */
void escaner_cancelar(void);
int escaner_activo(void);
/* Mientras escanea todo bloque es MEDIDOR_OCUPADO; el primero de vuelta es MEDIDOR_VOLVIO. */
UsoBloque escaner_bloque(const uint8_t *iq, size_t n, uint64_t pos);

#endif
