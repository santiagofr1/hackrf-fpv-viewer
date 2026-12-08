#include "salto.h"

#include "radio.h"

/* 12 ms de muestras a tirar (medido en vivo: con menos, la senal del dron se filtraba
 * en los otros canales) */
#define ESPERA (262144 + 131072)

static uint64_t desde;

void salto_ir(double mhz)
{
    radio_sintonizar(mhz);
    desde = radio_recibidos() + ESPERA;
}

int salto_asentado(uint64_t pos)
{
    return pos >= desde;
}
