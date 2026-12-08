/* Salto de frecuencia: resintoniza y espera a que el HackRF se asiente (necesita de 2 a 10 ms
 * y las muestras de ese rato son de la frecuencia vieja o estan distorsionadas). Lo usan el
 * medidor de canales y el escaner de banda. */
#ifndef SALTO_H
#define SALTO_H

#include <stdint.h>

/* Resintoniza y marca desde cuando valen las muestras. */
void salto_ir(double mhz);
/* 1 si el bloque que empieza en pos ya es de la frecuencia nueva. */
int salto_asentado(uint64_t pos);

#endif
