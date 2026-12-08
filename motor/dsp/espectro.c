#include "espectro.h"

#include <math.h>
#include <string.h>

static float hann[ESP_N], coseno[ESP_N / 2], seno[ESP_N / 2];
static uint16_t inverso[ESP_N];
static float norma;                 /* 1 / (suma de la ventana)^2, con la escala de int8 */
static int listo;

static void preparar(void)
{
    double suma = 0;
    for (int k = 0; k < ESP_N; k++) {
        hann[k] = (float)(0.5 - 0.5 * cos(2 * M_PI * k / ESP_N));
        suma += hann[k];
    }
    norma = (float)(1.0 / (suma * suma * 128.0 * 128.0));
    for (int k = 0; k < ESP_N / 2; k++) {
        coseno[k] = (float)cos(2 * M_PI * k / ESP_N);
        seno[k] = (float)-sin(2 * M_PI * k / ESP_N);
    }
    for (int k = 0; k < ESP_N; k++) {
        int r = 0;
        for (int b = 1; b < ESP_N; b <<= 1)
            r = (r << 1) | !!(k & b);
        inverso[k] = (uint16_t)r;
    }
    listo = 1;
}

void espectro_fft(float *re, float *im)
{
    if (!listo)
        preparar();
    for (int i = 0; i < ESP_N; i++) {
        int j = inverso[i];
        if (j > i) {
            float t = re[i]; re[i] = re[j]; re[j] = t;
            t = im[i]; im[i] = im[j]; im[j] = t;
        }
    }
    for (int largo = 2; largo <= ESP_N; largo <<= 1) {
        int medio = largo / 2, paso = ESP_N / largo;
        for (int i = 0; i < ESP_N; i += largo)
            for (int k = 0; k < medio; k++) {
                float c = coseno[k * paso], s = seno[k * paso];
                int a = i + k, b = a + medio;
                float tr = re[b] * c - im[b] * s, ti = re[b] * s + im[b] * c;
                re[b] = re[a] - tr;
                im[b] = im[a] - ti;
                re[a] += tr;
                im[a] += ti;
            }
    }
}

void espectro_reiniciar(Espectro *e)
{
    memset(e->acum, 0, sizeof e->acum);
    e->cuenta = 0;
}

void espectro_segmento(Espectro *e, const int8_t *iq)
{
    static float re[ESP_N], im[ESP_N];
    if (!listo)
        preparar();
    float mi = 0, mq = 0;
    for (int k = 0; k < ESP_N; k++) {
        mi += iq[2 * k];
        mq += iq[2 * k + 1];
    }
    mi /= ESP_N;
    mq /= ESP_N;
    for (int k = 0; k < ESP_N; k++) {
        re[k] = (iq[2 * k] - mi) * hann[k];
        im[k] = (iq[2 * k + 1] - mq) * hann[k];
    }
    espectro_fft(re, im);
    for (int k = 0; k < ESP_N; k++)
        e->acum[k] += re[k] * re[k] + im[k] * im[k];
    e->cuenta++;
}

void espectro_bloque(Espectro *e, const int8_t *iq, int n)
{
    e->giro = e->giro * 1664525u + 1013904223u;
    int desde = (int)((e->giro >> 8) % (unsigned)(n - ESP_N + 1));
    espectro_segmento(e, iq + 2 * desde);
}

void espectro_db(Espectro *e, float *db)
{
    float f = e->cuenta ? norma / (float)e->cuenta : 0;
    for (int k = 0; k < ESP_N; k++)
        db[(k + ESP_N / 2) % ESP_N] = 10 * log10f(e->acum[k] * f + 1e-20f);
    espectro_reiniciar(e);
}
