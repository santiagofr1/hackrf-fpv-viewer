#include "demod.h"

#include <math.h>
#include <string.h>

#include "filtros.h"

void demod_iniciar(Demod *d, int invertir)
{
    memset(d, 0, sizeof *d);
    d->invertir = invertir;
    filtro_pasabajos(d->h_iq, TAPS_IQ, 7.0e6);      /* saca ruido fuera del canal */
    filtro_pasabajos(d->h_luma, TAPS_LUMA, 3.0e6);  /* saca el color */
}

void demod_reiniciar(Demod *d, Ventana *w)
{
    memset(d->cola_i, 0, sizeof d->cola_i);
    memset(d->cola_q, 0, sizeof d->cola_q);
    d->prev_i = d->prev_q = 0;
    w->nv = w->nl = 0;
}

/* atan2 aproximado (error < 0.001 rad), mucho mas rapido que el de libm. */
static inline float fase_rapida(float y, float x)
{
    float ax = fabsf(x), ay = fabsf(y);
    float a = fminf(ax, ay) / (fmaxf(ax, ay) + 1e-12f);
    float s = a * a;
    float r = ((-0.0464964749f * s + 0.15931422f) * s - 0.327622764f) * s * a + a;
    r = ay > ax ? 1.57079637f - r : r;
    r = x < 0 ? 3.14159274f - r : r;
    return copysignf(r, y);
}

void demod_procesar(Demod *d, const int8_t *iq, int n, Ventana *w)
{
    static float ei[BLOQUE_MAX + TAPS_IQ], eq[BLOQUE_MAX + TAPS_IQ];
    static float fi[BLOQUE_MAX], fq[BLOQUE_MAX];

    if (w->nv + n > VENTANA_MAX)
        demod_reiniciar(d, w);

    /* Continua del receptor, estimada suavemente */
    float si = 0, sq = 0;
    for (int k = 0; k < n; k++) {
        si += iq[2 * k];
        sq += iq[2 * k + 1];
    }
    d->dc_i += 0.1f * (si / n - d->dc_i);
    d->dc_q += 0.1f * (sq / n - d->dc_q);

    memcpy(ei, d->cola_i, sizeof d->cola_i);
    memcpy(eq, d->cola_q, sizeof d->cola_q);
    for (int k = 0; k < n; k++) {
        ei[TAPS_IQ - 1 + k] = iq[2 * k] - d->dc_i;
        eq[TAPS_IQ - 1 + k] = iq[2 * k + 1] - d->dc_q;
    }
    memcpy(d->cola_i, ei + n, sizeof d->cola_i);
    memcpy(d->cola_q, eq + n, sizeof d->cola_q);
    fir(ei, fi, n, d->h_iq, TAPS_IQ);
    fir(eq, fq, n, d->h_iq, TAPS_IQ);

    float signo = d->invertir ? -1.0f : 1.0f;
    float *v = w->v + w->nv;
    v[0] = signo * fase_rapida(fq[0] * d->prev_i - fi[0] * d->prev_q,
                               fi[0] * d->prev_i + fq[0] * d->prev_q);
    for (int k = 1; k < n; k++)
        v[k] = signo * fase_rapida(fq[k] * fi[k - 1] - fi[k] * fq[k - 1],
                                   fi[k] * fi[k - 1] + fq[k] * fq[k - 1]);
    d->prev_i = fi[n - 1];
    d->prev_q = fq[n - 1];
    w->nv += n;

    /* luma[i] queda centrada en v[i]; las primeras 31 no tienen historia */
    int medio = TAPS_LUMA / 2;
    while (w->nl < medio && w->nl < w->nv) {
        w->luma[w->nl] = w->v[w->nl];
        w->nl++;
    }
    int nuevas = w->nv - medio - w->nl;
    if (nuevas > 0) {
        fir(w->v + w->nl - medio, w->luma + w->nl, nuevas, d->h_luma, TAPS_LUMA);
        w->nl += nuevas;
    }
}

void ventana_descartar(Ventana *w, int k)
{
    if (k > w->nl)
        k = w->nl;
    memmove(w->v, w->v + k, (size_t)(w->nv - k) * sizeof *w->v);
    memmove(w->luma, w->luma + k, (size_t)(w->nl - k) * sizeof *w->luma);
    w->nv -= k;
    w->nl -= k;
}
