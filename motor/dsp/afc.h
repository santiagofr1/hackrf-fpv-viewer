/* Control automatico de frecuencia (AFC): los VTX baratos se corren cientos de kHz.
 * Se mide el nivel del escalon de borrado (pedestal) de cada campo, que no depende de la
 * imagen, y se lo compara con el que tiene un VTX bien centrado. El error se integra de a
 * poco y se corrige mezclando la senal IQ antes de demodular (sin resintonizar). */
#ifndef AFC_H
#define AFC_H

#include "demod.h"
#include "sincro.h"

#define AFC_MAX_HZ 2.0e6        /* tope de la correccion */

typedef struct {
    int activo;
    double offset;              /* Hz que la senal esta corrida (lo que se esta corrigiendo) */
} Afc;

/* Pone la correccion en cero (al sintonizar a mano o al apagar el AFC). */
void afc_reiniciar(Afc *a, Demod *d);
/* Mide un campo ya decodificado y ajusta la correccion del demodulador. */
void afc_campo(Afc *a, Demod *d, const Ventana *w, const Campo *c);

#endif
