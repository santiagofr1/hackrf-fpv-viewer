#include "cuadro.h"

#include <stdlib.h>
#include <string.h>

#define FILA (ANCHO * 3)
#define MAX_CAMPOS_RUIDO 8.5    /* con senal debil se pierden campos: se promedia con uno de hasta 8 atras */
#define MAX_CAMPOS_MOV 4.5      /* campo de la misma paridad con que se mide el movimiento */

static uint8_t salida[2 * ALTO_MAX * FILA];

void cuadro_reiniciar(Cuadro *q)
{
    for (int i = 0; i < 3; i++)
        q->h[i].valido = 0;
}

static double periodo(const Campo *c)
{
    return c->norma->linea * (c->norma->tipo == NORMA_PAL ? 312.5 : 262.5);
}

static inline uint8_t medio(uint8_t a, uint8_t b)
{
    return (uint8_t)((a + b + 1) >> 1);
}

/* Muestra del campo k (limitado al borde) */
static inline const uint8_t *linea(const uint8_t *f, int k, int alto)
{
    return f + (size_t)(k < 0 ? 0 : k >= alto ? alto - 1 : k) * FILA;
}

/* Bob: las lineas del campo en sus filas y las otras filas interpoladas entre vecinas. */
static void bob(const uint8_t *f, int alto, int sup, uint8_t *out)
{
    for (int k = 0; k < alto; k++) {
        memcpy(out + (size_t)(2 * k + !sup) * FILA, linea(f, k, alto), FILA);
        const uint8_t *a = linea(f, sup ? k : k - 1, alto), *b = linea(f, sup ? k + 1 : k, alto);
        uint8_t *o = out + (size_t)(2 * k + sup) * FILA;
        for (int i = 0; i < FILA; i++)
            o[i] = medio(a[i], b[i]);
    }
}

/* Maximo en 3 vecinos horizontales, dos veces: alcance +-2 pixeles. */
static void ensanchar(uint8_t *m, int alto)
{
    static uint8_t t[PIXELES];
    for (int pasada = 0; pasada < 2; pasada++) {
        for (int l = 0; l < alto; l++) {
            const uint8_t *f = m + l * ANCHO;
            uint8_t *g = t + l * ANCHO;
            g[0] = f[0] > f[1] ? f[0] : f[1];
            g[ANCHO - 1] = f[ANCHO - 1] > f[ANCHO - 2] ? f[ANCHO - 1] : f[ANCHO - 2];
            for (int x = 1; x < ANCHO - 1; x++) {
                uint8_t v = f[x] > f[x - 1] ? f[x] : f[x - 1];
                g[x] = v > f[x + 1] ? v : f[x + 1];
            }
        }
        memcpy(m, t, (size_t)alto * ANCHO);
    }
}

/* Tejido con movimiento: las filas del otro campo vienen del campo anterior `p`, salvo donde
 * hubo movimiento respecto del campo de su misma paridad `s`: ahi se interpolan del actual. */
static void tejer(const CampoGuardado *cur, const CampoGuardado *p, const CampoGuardado *s,
                  uint8_t *out)
{
    static uint8_t mov[PIXELES];
    int alto = cur->alto, sup = cur->superior;
    int mediana = 0;
    if (s)
        mediana = ruido_diferencia(cur->y, s->y, alto, mov);
    int m0 = 2 * mediana + 8, m1 = m0 + (2 * mediana > 24 ? 2 * mediana : 24);
    if (m0 > 50)
        m0 = 50;
    if (s)
        ensanchar(mov, alto);
    for (int k = 0; k < alto; k++) {
        memcpy(out + (size_t)(2 * k + !sup) * FILA, linea(cur->rgb, k, alto), FILA);
        const uint8_t *a = linea(cur->rgb, sup ? k : k - 1, alto),
                      *b = linea(cur->rgb, sup ? k + 1 : k, alto), *o = p->rgb + (size_t)k * FILA;
        int k0 = sup ? k : k - 1 < 0 ? 0 : k - 1, k1 = sup ? (k + 1 < alto ? k + 1 : k) : k;
        const uint8_t *ma = mov + (size_t)k0 * ANCHO, *mb = mov + (size_t)k1 * ANCHO;
        uint8_t *d = out + (size_t)(2 * k + sup) * FILA;
        for (int x = 0; x < ANCHO; x++) {
            int q = ma[x] > mb[x] ? ma[x] : mb[x];
            int w = !s || q >= m1 ? 256 : q <= m0 ? 0 : (q - m0) * 256 / (m1 - m0);
            for (int ch = 0; ch < 3; ch++) {
                int i = 3 * x + ch, interp = medio(a[i], b[i]);
                d[i] = (uint8_t)((w * interp + (256 - w) * o[i] + 128) >> 8);
            }
        }
    }
}

/* Campo guardado mas reciente de esa paridad, de no mas de `max_campos` campos atras.
 * Mira desde el que esta `desde` lugares antes del ultimo. */
static const CampoGuardado *buscar(const Cuadro *q, int sup, const Campo *c, uint64_t t, int desde,
                                   double max_campos)
{
    for (int i = desde; i < 3; i++) {
        const CampoGuardado *g = &q->h[(q->ultimo + 3 - i) % 3];
        if (g->valido && g->superior == sup && g->norma == c->norma->tipo
            && t - g->t < (uint64_t)(max_campos * periodo(c)))
            return g;
    }
    return NULL;
}

const uint8_t *cuadro_procesar(Cuadro *q, int deint, int ruido, const Campo *c, uint64_t t,
                               uint8_t *rgb, int *alto)
{
    int n = c->norma->alto;
    *alto = n;
    if (deint == DEINT_CAMPO && !ruido) {
        cuadro_reiniciar(q);
        return rgb;
    }
    CampoGuardado *cur = &q->h[(q->ultimo + 1) % 3];
    const CampoGuardado *ref = ruido ? buscar(q, c->superior, c, t, 0, MAX_CAMPOS_RUIDO) : NULL;
    if (ref == cur)
        ref = NULL;
    ruido_campo(ruido, c, ref, rgb, cur->y);
    memcpy(cur->rgb, rgb, (size_t)n * FILA);
    cur->superior = c->superior;
    cur->alto = n;
    cur->norma = c->norma->tipo;
    cur->t = t;
    cur->valido = 1;
    q->ultimo = (q->ultimo + 1) % 3;
    if (deint == DEINT_CAMPO)
        return rgb;

    *alto = 2 * n;
    const CampoGuardado *otro = buscar(q, !c->superior, c, t, 1, 1.5);
    if (deint == DEINT_TEJIDO && otro && t - otro->t < (uint64_t)(1.5 * periodo(c)))
        tejer(cur, otro, buscar(q, c->superior, c, t, 1, MAX_CAMPOS_MOV), salida);
    else
        bob(cur->rgb, n, c->superior, salida);
    return salida;
}
