#include "demod.h"

#include <math.h>
#include <string.h>

#include "filtros.h"
#include "norma.h"

void demod_iniciar(Demod *d, int invertir, double corte_mhz)
{
    memset(d, 0, sizeof *d);
    d->invertir = invertir;
    d->fase_r = 1;
    filtro_pasabajos(d->h_iq, TAPS_IQ, corte_mhz * 1e6);   /* saca ruido fuera del canal */
    filtro_pasabajos(d->h_luma, TAPS_LUMA, 3.0e6);  /* saca el color */
    /* H(s) = (1 + s tz) / (1 + s tp): polo en 1 MHz, cero en 2 MHz, ganancia 1 en continua y 0.5 arriba */
    double tp = 1 / (2 * M_PI * 1.0e6), tz = 1 / (2 * M_PI * 2.0e6), k = 2 * FS;
    d->de_b0 = (float)((1 + k * tz) / (1 + k * tp));
    d->de_b1 = (float)((1 - k * tz) / (1 + k * tp));
    d->de_a1 = (float)((1 - k * tp) / (1 + k * tp));
}

void demod_desplazar(Demod *d, double hz)
{
    d->giro = 2 * M_PI * hz / FS;
    for (int k = 0; k < TRAMO; k++) {
        d->tabla_r[k] = (float)cos(d->giro * k);
        d->tabla_i[k] = (float)-sin(d->giro * k);
    }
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
    if (d->giro != 0) {         /* mezcla con e^(-j giro k): corre la portadora al centro */
        double pr = d->fase_r, pi = d->fase_i, cr = cos(d->giro * TRAMO), ci = -sin(d->giro * TRAMO);
        for (int t = 0; t < n; t += TRAMO) {
            float fr = (float)pr, fi_ = (float)pi;
            int m = n - t < TRAMO ? n - t : TRAMO;
            for (int k = 0; k < m; k++) {
                float r = fr * d->tabla_r[k] - fi_ * d->tabla_i[k];
                float s = fr * d->tabla_i[k] + fi_ * d->tabla_r[k];
                float x = ei[TAPS_IQ - 1 + t + k], y = eq[TAPS_IQ - 1 + t + k];
                ei[TAPS_IQ - 1 + t + k] = x * r - y * s;
                eq[TAPS_IQ - 1 + t + k] = x * s + y * r;
            }
            double tr = pr * cr - pi * ci;
            pi = pr * ci + pi * cr;
            pr = tr;
        }
        /* el ultimo tramo puede ser corto: la fase sigue desde n, no desde un multiplo de TRAMO */
        if (n % TRAMO) {
            int m = n % TRAMO;
            double ang = d->giro * (TRAMO - m);
            double a_r = cos(ang), a_i = sin(ang);      /* deshace lo que sobro */
            double tr = pr * a_r - pi * a_i;
            pi = pr * a_i + pi * a_r;
            pr = tr;
        }
        double mod = 1 / sqrt(pr * pr + pi * pi);       /* evita que la amplitud se desvie */
        d->fase_r = pr * mod;
        d->fase_i = pi * mod;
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
    if (d->deenfasis) {
        float x1 = d->de_x, y1 = d->de_y;
        for (int k = 0; k < n; k++) {
            float x = v[k];
            y1 = d->de_b0 * x + d->de_b1 * x1 - d->de_a1 * y1;
            x1 = x;
            v[k] = y1;
        }
        d->de_x = x1;
        d->de_y = y1;
    }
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
