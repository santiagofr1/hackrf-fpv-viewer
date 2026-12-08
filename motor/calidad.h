/* Calidad de la senal: enganche (campos y lineas) y relacion senal/ruido.
 * Todo se calcula sobre lo decodificado: sin video los valores son 0 y sin SNR. */
#ifndef CALIDAD_H
#define CALIDAD_H

#include "demod.h"
#include "sincro.h"

typedef struct {
    int lock_campos;    /* % de los campos esperados que se decodificaron (ultimo segundo) */
    int lock_lineas;    /* % de las lineas con su sync horizontal en su lugar */
    int hay_snr;        /* 0 si no hay video que medir */
    float snr;          /* dB */
    unsigned perdidos;  /* campos perdidos desde que engancho (se borra al sintonizar) */
} Calidad;

void calidad_reiniciar(void);
/* Avisa que se procesaron n muestras IQ (el tiempo que corre). */
void calidad_muestras(int n);
/* Avisa de un campo decodificado y mide el ruido en sus pulsos de sync. */
void calidad_campo(const Ventana *w, const Campo *c);
/* Cada medio segundo de senal procesada completa q y devuelve 1. */
int calidad_resultado(Calidad *q);

#endif
