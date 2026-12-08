#include "calidad.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

#define PERIODO (FS / 2)        /* muestras entre informes */
#define PERIODOS 2              /* el enganche se promedia sobre el ultimo segundo */
#define SNR_MAX 60.0f           /* sin ruido medible se informa este tope */
#define PUNTOS 21

typedef struct {
    double esperados;
    int campos, lineas_bien, lineas;
    double snr_suma;
    int snr_n;
} Tramo;

static Tramo historia[PERIODOS], actual;
static int n_historia;
static double muestras;         /* dentro del periodo */
static double campos_por_s = 50;
static double esperados_total, decodificados;   /* desde el primer campo */
static int enganchado;

void calidad_reiniciar(void)
{
    memset(historia, 0, sizeof historia);
    memset(&actual, 0, sizeof actual);
    n_historia = 0;
    muestras = esperados_total = decodificados = 0;
    enganchado = 0;
}

void calidad_muestras(int n)
{
    muestras += n;
    double campos = n / FS * campos_por_s;
    actual.esperados += campos;
    if (enganchado)
        esperados_total += campos;
}

static int comparar(const void *a, const void *b)
{
    float d = *(const float *)a - *(const float *)b;
    return (d > 0) - (d < 0);
}

static float mediana(float *x, int n)
{
    qsort(x, (size_t)n, sizeof *x, comparar);
    return x[n / 2];
}

/* SNR en dB: sync a negro sobre el ruido de la punta del sync (plana). 0 si no se puede. */
static int medir_snr(const Ventana *w, const Campo *c, float *db)
{
    float punta[ALTO_MAX], ruido[ALTO_MAX], porche[ALTO_MAX];
    int n = 0;
    for (int l = 0; l < c->norma->alto; l++) {
        int p0 = (int)(c->comienzo[l] + 1.0e-6 * FS);
        int p1 = (int)(c->comienzo[l] + 3.6e-6 * FS);
        int q0 = (int)(c->comienzo[l] + 8.2e-6 * FS);
        int q1 = (int)(c->comienzo[l] + 9.2e-6 * FS);
        if (p0 < 0 || q1 >= w->nl)
            continue;
        double s = 0, s2 = 0, q = 0;
        int k = 0, kq = 0;
        double paso = (double)(p1 - p0) / (PUNTOS - 1);
        for (int i = 0; i < PUNTOS; i++, k++) {
            float x = w->luma[p0 + (int)(i * paso)];
            s += x;
            s2 += (double)x * x;
        }
        for (int p = q0; p <= q1; p++, kq++)
            q += w->luma[p];
        double media = s / k, var = (s2 - k * media * media) / (k - 1);
        punta[n] = (float)media;
        ruido[n] = (float)sqrt(var > 0 ? var : 0);
        porche[n++] = (float)(q / kq);
    }
    if (n < 60)
        return 0;
    float a = mediana(porche, n) - mediana(punta, n);
    float sigma = mediana(ruido, n);
    if (!(a > 0))
        return 0;
    *db = 20 * log10f(a / (sigma + 1e-9f));
    if (*db > SNR_MAX)
        *db = SNR_MAX;
    return 1;
}

void calidad_campo(const Ventana *w, const Campo *c)
{
    campos_por_s = c->norma->tipo == NORMA_PAL ? 50.0 : 60.0 / 1.001;
    if (!enganchado) {
        enganchado = 1;
        esperados_total = 1;
    }
    decodificados++;
    actual.campos++;
    actual.lineas_bien += c->lineas_bien;
    actual.lineas += c->norma->alto;
    float snr;
    if (medir_snr(w, c, &snr)) {
        actual.snr_suma += snr;
        actual.snr_n++;
    }
}

int calidad_resultado(Calidad *q)
{
    if (muestras < PERIODO)
        return 0;
    muestras -= PERIODO;
    if (n_historia == PERIODOS)
        memmove(historia, historia + 1, sizeof historia - sizeof *historia);
    else
        n_historia++;
    historia[n_historia - 1] = actual;
    memset(&actual, 0, sizeof actual);

    Tramo t = { 0 };
    for (int i = 0; i < n_historia; i++) {
        t.esperados += historia[i].esperados;
        t.campos += historia[i].campos;
        t.lineas_bien += historia[i].lineas_bien;
        t.lineas += historia[i].lineas;
        t.snr_suma += historia[i].snr_suma;
        t.snr_n += historia[i].snr_n;
    }
    double lock = t.esperados > 0 ? 100.0 * t.campos / t.esperados : 0;
    q->lock_campos = (int)(lock > 100 ? 100 : lock + 0.5);
    q->lock_lineas = t.lineas ? (int)(100.0 * t.lineas_bien / t.lineas + 0.5) : 0;
    q->hay_snr = t.snr_n > 0;
    q->snr = q->hay_snr ? (float)(t.snr_suma / t.snr_n) : 0;
    double debe = enganchado ? floor(esperados_total - decodificados + 0.5) : 0;
    q->perdidos = debe > 0 ? (unsigned)debe : 0;
    return 1;
}
