#include "sincro.h"

#include <math.h>
#include <stdlib.h>

#define BINS 1024
#define MAX_FLANCOS 8192
#define US(t) ((int)((t) * 1e-6 * FS))

static int acum[VENTANA_MAX + 1];   /* muestras en nivel de sync hasta cada punto */

/* Percentiles 2 y 99 del brillo, por histograma. */
static void extremos(const float *x, int n, float *bajo, float *alto)
{
    int h[BINS] = { 0 }, total = 0;
    for (int i = 0; i < n; i += 7) {
        int b = (int)((x[i] + (float)M_PI) / (2 * (float)M_PI) * BINS);
        h[b < 0 ? 0 : b >= BINS ? BINS - 1 : b]++;
        total++;
    }
    int suma = 0, b = 0;
    while (b < BINS - 1 && (suma += h[b]) < total * 0.02)
        b++;
    *bajo = (float)(b * 2 * M_PI / BINS - M_PI);
    while (b < BINS - 1 && suma < total * 0.99)
        suma += h[++b];
    *alto = (float)(b * 2 * M_PI / BINS - M_PI);
}

static int tiempo_bajo(int desde, int ventana, int n)
{
    int hasta = desde + ventana < n ? desde + ventana : n;
    return acum[hasta] - acum[desde];
}

static int comparar(const void *a, const void *b)
{
    float d = *(const float *)a - *(const float *)b;
    return (d > 0) - (d < 0);
}

/* Mediana movil de 9 lineas, repitiendo los bordes. */
static void mediana9(const float *x, float *y, int n)
{
    for (int i = 0; i < n; i++) {
        float v[9];
        for (int k = 0; k < 9; k++) {
            int j = i + k - 4;
            v[k] = x[j < 0 ? 0 : j >= n ? n - 1 : j];
        }
        qsort(v, 9, sizeof *v, comparar);
        y[i] = v[4];
    }
}

static ResultadoSincro sin_video(const Ventana *w, Campo *c)
{
    int limite = (int)(700 * NORMAS[NORMA_PAL].linea);
    if (w->nl < limite)
        return SINCRO_FALTAN;
    c->consumido = w->nl - (int)(350 * NORMAS[NORMA_PAL].linea);
    return SINCRO_NADA;
}

ResultadoSincro sincro_buscar(const Ventana *w, TipoNorma forzada, Campo *c)
{
    static int flancos[MAX_FLANCOS], horiz[MAX_FLANCOS];
    int n = w->nl;
    if (n < (int)(250 * NORMAS[NORMA_NTSC].linea))
        return SINCRO_FALTAN;

    float punta, alto;
    extremos(w->luma, n, &punta, &alto);
    float umbral = punta + 0.15f * (alto - punta);

    int nf = 0, tope = n - (int)NORMAS[NORMA_PAL].linea;
    acum[0] = 0;
    int antes = 1;
    for (int i = 0; i < n; i++) {
        int bajo = w->luma[i] < umbral;
        acum[i + 1] = acum[i] + bajo;
        if (bajo && !antes && i < tope && nf < MAX_FLANCOS)
            flancos[nf++] = i;
        antes = bajo;
    }

    /* Pulsos de sincronismo horizontal (~4.7 us) */
    int nh = 0;
    for (int k = 0; k < nf; k++) {
        int ancho = tiempo_bajo(flancos[k], US(8), n);
        if (ancho > US(3.5) && ancho < US(6.0))
            horiz[nh++] = flancos[k];
    }
    if (nh < 100)
        return sin_video(w, c);

    /* En automatico la norma sale del tiempo entre pulsos: PAL 64.0 us, NTSC 63.56 us */
    double suma = 0;
    int cuantos = 0;
    for (int k = 1; k < nh; k++) {
        double d = (horiz[k] - horiz[k - 1]) / FS * 1e6;
        if (d > 62.5 && d < 65.0) {
            suma += d;
            cuantos++;
        }
    }
    if (cuantos < 50)
        return sin_video(w, c);
    TipoNorma tipo = forzada != NORMA_AUTO ? forzada
                   : suma / cuantos > 63.78 ? NORMA_PAL : NORMA_NTSC;
    const Norma *nm = &NORMAS[tipo];
    double linea = nm->linea;

    /* Sincronismo vertical: grupo de pulsos largos, uno cada media linea */
    int ventana = US(25), vsync = -1, inicio = -1, anterior = 0, largo = 0;
    for (int k = 0; k <= nf && vsync < 0; k++) {
        int es_largo = k < nf && tiempo_bajo(flancos[k], ventana, n) > 0.75 * ventana;
        if (k < nf && !es_largo)
            continue;
        if (k == nf || (largo && flancos[k] - anterior > linea)) {
            if (largo >= 4 && inicio > linea)
                vsync = inicio;
            largo = 0;
        }
        if (k < nf) {
            if (!largo)
                inicio = flancos[k];
            anterior = flancos[k];
            largo++;
        }
    }
    if (vsync < 0)
        return sin_video(w, c);
    if (vsync + (nm->salto + nm->alto + 2) * linea > n)
        return SINCRO_FALTAN;
    c->norma = nm;
    c->consumido = (int)(vsync + (nm->salto + nm->alto) * linea);

    /* La fase horizontal sale de TODOS los pulsos de linea, no del vertical
     * (el vertical cae a veces a media linea y corria la imagen media pantalla) */
    double sx = 0, sy = 0;
    for (int k = 0; k < nh; k++) {
        double a = 2 * M_PI * fmod(horiz[k], linea) / linea;
        sx += cos(a);
        sy += sin(a);
    }
    double fase = atan2(sy, sx) / (2 * M_PI) * linea;
    /* Paridad: los pulsos largos del campo de arriba arrancan a media linea de la grilla
     * (en PAL y NTSC); la primera linea visible es floor(d + 0.25) + salto en los dos campos,
     * asi la linea k de cada campo cae en el mismo lugar de la imagen (a media linea). */
    double d = (vsync - fase) / linea, frac = d - floor(d);
    c->superior = frac >= 0.25 && frac < 0.75;
    double primera = floor(d + 0.25) + nm->salto;

    /* Correccion fina: error de cada linea respecto de la grilla, suavizado */
    float error[ALTO_MAX], suave[ALTO_MAX];
    int bien[ALTO_MAX], nb = 0, j = 0;
    for (int i = 0; i < nm->alto; i++) {
        double g = fase + (primera + i) * linea;
        c->comienzo[i] = g;
        while (j + 1 < nh && fabs(horiz[j + 1] - g) <= fabs(horiz[j] - g))
            j++;
        error[i] = (float)(horiz[j] - g);
        c->linea_ok[i] = fabsf(error[i]) < US(3);
        if (c->linea_ok[i])
            bien[nb++] = i;
    }
    if (nb < 60)
        return SINCRO_NADA;
    c->lineas_bien = nb;
    for (int i = 0, k = 0; i < nm->alto; i++) {     /* interpolar las malas */
        while (k + 1 < nb && bien[k + 1] <= i)
            k++;
        int a = bien[k], b = k + 1 < nb ? bien[k + 1] : a;
        float t = b > a && i > a ? (float)(i - a) / (b - a) : 0;
        suave[i] = error[a] + t * (error[b] - error[a]);
    }
    mediana9(suave, error, nm->alto);
    for (int i = 0; i < nm->alto; i++)
        c->comienzo[i] += error[i];
    return SINCRO_CAMPO;
}
