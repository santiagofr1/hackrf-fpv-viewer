/* Sincronismo: encuentra cada campo y donde empieza cada una de sus lineas. */
#ifndef SINCRO_H
#define SINCRO_H

#include "demod.h"
#include "norma.h"

typedef struct {
    const Norma *norma;
    double comienzo[ALTO_MAX];  /* muestra donde arranca cada linea */
    int consumido;              /* muestras que ya se pueden descartar */
    int lineas_bien;            /* lineas cuyo sync horizontal cae donde se esperaba */
} Campo;

typedef enum {
    SINCRO_FALTAN,      /* todavia no entro el campo completo */
    SINCRO_CAMPO,       /* campo listo para dibujar */
    SINCRO_NADA         /* no hay video: descartar `consumido` */
} ResultadoSincro;

ResultadoSincro sincro_buscar(const Ventana *w, TipoNorma forzada, Campo *campo);

#endif
