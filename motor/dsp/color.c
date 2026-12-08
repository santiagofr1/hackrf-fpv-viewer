#include "color.h"

#include <complex.h>
#include <math.h>
#include <stdlib.h>

#include "filtros.h"

#define TAPS 63
#define N_BURST 24

static float taps_re[2][TAPS], taps_im[2][TAPS];    /* pasabanda en la subportadora */

void color_iniciar(void)
{
    float h[TAPS];
    filtro_pasabajos(h, TAPS, 1.1e6);
    for (int n = 0; n < 2; n++)
        for (int k = 0; k < TAPS; k++) {
            double a = -2 * M_PI * NORMAS[n].fsc / FS * (k - TAPS / 2);
            taps_re[n][k] = (float)(h[k] * cos(a));
            taps_im[n][k] = (float)(h[k] * sin(a));
        }
}

/* Croma en banda base alrededor de la muestra p. */
static float complex croma(const Ventana *w, const Norma *nm, int p)
{
    const float *x = w->v + p - TAPS / 2;
    const float *tr = taps_re[nm->tipo], *ti = taps_im[nm->tipo];
    float re = 0, im = 0;
    for (int k = 0; k < TAPS; k++) {
        re += tr[k] * x[k];
        im += ti[k] * x[k];
    }
    float a = (float)(-2 * M_PI * fmod(p * (nm->fsc / FS), 1.0));
    return (re + I * im) * (cosf(a) + I * sinf(a));
}

static int comparar(const void *a, const void *b)
{
    float d = *(const float *)a - *(const float *)b;
    return (d > 0) - (d < 0);
}

/* Posicion en la ventana del punto i (de n) entre dos tiempos de una linea. */
static int punto(const Ventana *w, double comienzo, double desde_us, double hasta_us,
                 int i, int n)
{
    double t = desde_us + (hasta_us - desde_us) * i / (n - 1);
    int p = (int)(comienzo + t * 1e-6 * FS);
    int min = TAPS / 2, max = w->nl - TAPS;
    return p < min ? min : p > max ? max : p;
}

static float mediana_nivel(const Ventana *w, const Campo *c, double desde, double hasta)
{
    static float v[ALTO_MAX * N_BURST];
    int n = 0;
    for (int l = 0; l < c->norma->alto; l++)
        for (int i = 0; i < N_BURST; i++)
            v[n++] = w->luma[punto(w, c->comienzo[l], desde, hasta, i, N_BURST)];
    qsort(v, (size_t)n, sizeof *v, comparar);
    return v[n / 2];
}

static inline uint8_t byte(float x)
{
    return (uint8_t)(fminf(fmaxf(x, 0.0f), 1.0f) * 255.0f);
}

int color_dibujar(const Ventana *w, const Campo *c, int con_color, uint8_t *rgb)
{
    const Norma *nm = c->norma;
    int alto = nm->alto, pal = nm->tipo == NORMA_PAL;

    float negro = mediana_nivel(w, c, 5.5, 8.5);
    float sync = mediana_nivel(w, c, 0.8, 3.8);
    float escala = (negro - sync) * nm->blanco;     /* el sync fija el brillo */
    if (escala <= 0)
        return 0;

    float complex burst[ALTO_MAX], ref[ALTO_MAX];
    float signo[ALTO_MAX], amp[ALTO_MAX], amp_media = 0;
    if (con_color) {
        for (int l = 0; l < alto; l++) {
            float complex s = 0;
            for (int i = 0; i < N_BURST; i++)
                s += croma(w, nm, punto(w, c->comienzo[l], nm->burst0_us,
                                        nm->burst1_us, i, N_BURST));
            burst[l] = s / N_BURST;
            amp[l] = cabsf(burst[l]);
            signo[l] = 1;
        }
        qsort(amp, (size_t)alto, sizeof *amp, comparar);
        amp_media = amp[alto / 2] / escala;
    }
    int hay_burst = con_color && amp_media > 0.02f;

    if (hay_burst && pal) {
        /* PAL invierte V linea por medio y el burst salta +-45 grados */
        float voto = 0;
        for (int l = 1; l < alto; l++) {
            float s = -cimagf(burst[l] * conjf(burst[l - 1]));
            voto += (s > 0 ? 1 : -1) * (l & 1 ? -1 : 1);
        }
        for (int l = 0; l < alto; l++) {
            signo[l] = (l & 1 ? -1.0f : 1.0f) * (voto >= 0 ? 1.0f : -1.0f);
            burst[l] *= cexpf(I * signo[l] * (float)M_PI / 4);
        }
    }
    if (hay_burst)
        for (int l = 0; l < alto; l++) {
            float complex s = burst[l];
            if (pal) {      /* promedio de 5 lineas para una referencia estable */
                s = 0;
                for (int k = l - 2; k <= l + 2; k++)
                    s += burst[k < 0 ? 0 : k >= alto ? alto - 1 : k];
            }
            ref[l] = I * conjf(s) / (cabsf(s) + 1e-9f);
        }

    float u_ant[ANCHO] = { 0 }, v_ant[ANCHO] = { 0 };
    float k_sat = hay_burst ? nm->amp_burst / amp_media : 0;  /* el burst fija la saturacion */
    for (int l = 0; l < alto; l++) {
        uint8_t *fila = rgb + l * ANCHO * 3;
        for (int x = 0; x < ANCHO; x++) {
            int p = punto(w, c->comienzo[l], nm->ini_us, nm->fin_us, x, ANCHO);
            float y = (w->luma[p] - negro) / escala;
            float u = 0, v = 0;
            if (hay_burst) {
                float complex z = croma(w, nm, p) * ref[l] / escala;
                u = -cimagf(z) * k_sat;
                v = crealf(z) * k_sat * signo[l];
                if (pal) {  /* promediar con la linea anterior corrige el tono */
                    float u0 = u, v0 = v;
                    if (l) {
                        u = (u + u_ant[x]) / 2;
                        v = (v + v_ant[x]) / 2;
                    }
                    u_ant[x] = u0;
                    v_ant[x] = v0;
                }
            }
            fila[3 * x] = byte(y + 1.14f * v);
            fila[3 * x + 1] = byte(y - 0.395f * u - 0.581f * v);
            fila[3 * x + 2] = byte(y + 2.032f * u);
        }
    }
    return 1;
}
