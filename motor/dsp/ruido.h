/* Reduccion de ruido temporal para senales debiles, sobre campos ya decodificados (RGB). */
#ifndef RUIDO_H
#define RUIDO_H

#include <stdint.h>

#include "norma.h"
#include "sincro.h"

#define PIXELES (ANCHO * ALTO_MAX)

/* Nivel pedido por la interfaz: ademas de 0 nada, 1 suave y 2 fuerte, 3 = automatico (segun la
 * relacion senal/ruido medida, ver ruido_auto_nivel). */
#define RUIDO_AUTO 3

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

/* Nivel automatico (0, 1 o 2) para una relacion senal/ruido `snr` (dB) ya suavizada, sabiendo el
 * nivel `actual`. Nada desde 30 dB, suave entre 20 y 30, fuerte debajo de 20; para no oscilar
 * en el borde, el umbral se corre 2 dB hacia el nivel actual (histeresis). */
int ruido_auto_nivel(int actual, float snr);

#endif
