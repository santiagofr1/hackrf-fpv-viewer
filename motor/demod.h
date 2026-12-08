/* Demodulacion FM: bytes IQ -> senal de video compuesto. */
#ifndef DEMOD_H
#define DEMOD_H

#include <stdint.h>

#define VENTANA_MAX (1 << 20)   /* muestras: unos 3 campos */
#define BLOQUE_MAX 32768        /* muestras IQ por llamada */
#define TAPS_IQ 31
#define TAPS_LUMA 63

typedef struct {
    float v[VENTANA_MAX];       /* compuesto completo (con color) */
    float luma[VENTANA_MAX];    /* solo brillo y sincronismo, alineado con v */
    int nv, nl;                 /* muestras validas en cada uno */
} Ventana;

typedef struct {
    float h_iq[TAPS_IQ], h_luma[TAPS_LUMA];
    float cola_i[TAPS_IQ - 1], cola_q[TAPS_IQ - 1];
    float prev_i, prev_q;
    float dc_i, dc_q;
    int invertir;
} Demod;

void demod_iniciar(Demod *d, int invertir);
/* Olvida la historia (despues de un corte en la senal). */
void demod_reiniciar(Demod *d, Ventana *w);
/* Agrega n muestras IQ (2*n bytes) al final de la ventana. */
void demod_procesar(Demod *d, const int8_t *iq, int n, Ventana *w);
/* Quita las primeras k muestras de la ventana. */
void ventana_descartar(Ventana *w, int k);

#endif
