/* Demodulacion FM: bytes IQ -> senal de video compuesto. */
#ifndef DEMOD_H
#define DEMOD_H

#include <stdint.h>

#define VENTANA_MAX 1310720     /* muestras: unos 3 campos a 20 MS/s */
#define BLOQUE_MAX 32768        /* muestras IQ por llamada */
#define TAPS_IQ 31
#define TRAMO 256               /* muestras que comparten una fase en la mezcla */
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
    int deenfasis;              /* 1 = estante de desenfasis sobre el compuesto */
    float de_b0, de_b1, de_a1, de_x, de_y;
    double giro;                /* rad/muestra que se le resta a la senal (AFC) */
    double fase_r, fase_i;      /* fase del oscilador de esa resta, al inicio del bloque */
    float tabla_r[TRAMO], tabla_i[TRAMO];   /* e^(-j giro k), k = 0..TRAMO-1 */
} Demod;

/* corte_mhz: el pasabajos de IQ antes del discriminador (a cada lado de la portadora). */
void demod_iniciar(Demod *d, int invertir, double corte_mhz);
/* Desenfasis de video opcional: baja los agudos hasta la mitad (-6 dB), que es lo que
 * deshace la preenfasis de algunos VTX. Un estante de un polo y un cero, en el compuesto. */
/* Corrige un corrimiento de frecuencia: resta hz a la senal antes de demodular. */
void demod_desplazar(Demod *d, double hz);
/* Olvida la historia (despues de un corte en la senal). */
void demod_reiniciar(Demod *d, Ventana *w);
/* Agrega n muestras IQ (2*n bytes) al final de la ventana. */
void demod_procesar(Demod *d, const int8_t *iq, int n, Ventana *w);
/* Quita las primeras k muestras de la ventana. */
void ventana_descartar(Ventana *w, int k);

#endif
