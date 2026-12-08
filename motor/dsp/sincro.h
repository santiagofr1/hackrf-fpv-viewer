/* Sincronismo: encuentra cada campo y donde empieza cada una de sus lineas. */
#ifndef SINCRO_H
#define SINCRO_H

#include <stdint.h>

#include "demod.h"
#include "norma.h"

typedef struct {
    const Norma *norma;
    double comienzo[ALTO_MAX];  /* muestra donde arranca cada linea */
    int consumido;              /* muestras que ya se pueden descartar */
    int lineas_bien;            /* lineas cuyo sync horizontal cae donde se esperaba */
    uint8_t linea_ok[ALTO_MAX]; /* 1 si el sync de esa linea cayo donde se esperaba */
    int superior;               /* 1 = campo de arriba (filas pares del cuadro), 0 = el de abajo */
} Campo;

typedef enum {
    SINCRO_FALTAN,      /* todavia no entro el campo completo */
    SINCRO_CAMPO,       /* campo listo para dibujar */
    SINCRO_NADA         /* no hay video: descartar `consumido` */
} ResultadoSincro;

ResultadoSincro sincro_buscar(const Ventana *w, TipoNorma forzada, Campo *campo);

#endif
