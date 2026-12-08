/* Reduccion de ruido temporal para senales debiles, sobre campos ya decodificados (RGB). */
#ifndef RUIDO_H
#define RUIDO_H

#include <stdint.h>

#include "norma.h"
#include "sincro.h"

#define PIXELES (ANCHO * ALTO_MAX)

typedef struct {
    uint8_t rgb[PIXELES * 3];   /* salida del campo (ya sin ruido) */
    uint8_t y[PIXELES];         /* su brillo */
    int valido, superior, alto, norma;
    uint64_t t;                 /* muestra IQ donde termino el campo */
} CampoGuardado;

/* Brillo (0-255) de cada pixel. */
void ruido_brillo(const uint8_t *rgb, int n, uint8_t *y);

/* Diferencia temporal |a - b| suavizada 3x3 en s (alto x ANCHO). Devuelve su mediana,
 * que en una imagen casi quieta es el nivel de ruido. */
int ruido_diferencia(const uint8_t *a, const uint8_t *b, int alto, uint8_t *s);

/* Promedia el campo `rgb` (en el lugar) con el anterior de su paridad, `ref` (o NULL), segun
 * el movimiento: poco movimiento -> promedio fuerte, mucho -> el campo actual tal cual.
 * nivel 1 = suave, 2 = fuerte. Tambien rellena con `ref` las lineas sin sync (y con nivel 2 las
 * muy ruidosas). `y` es el brillo del campo actual (se calcula aca). Devuelve lineas rellenadas. */
int ruido_campo(int nivel, const Campo *c, const CampoGuardado *ref, uint8_t *rgb, uint8_t *y);

#endif
