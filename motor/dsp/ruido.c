#include "ruido.h"

#include <stdlib.h>
#include <string.h>

static const int K_MAX[3] = { 0, 128, 205 };    /* peso maximo del campo anterior, de 256 */

void ruido_brillo(const uint8_t *rgb, int n, uint8_t *y)
{
    for (int i = 0; i < n; i++)
        y[i] = (uint8_t)((77 * rgb[3 * i] + 150 * rgb[3 * i + 1] + 29 * rgb[3 * i + 2]) >> 8);
}

int ruido_diferencia(const uint8_t *a, const uint8_t *b, int alto, uint8_t *s)
{
    static uint8_t d[PIXELES], t[PIXELES];
    int n = alto * ANCHO;
    for (int i = 0; i < n; i++)
        d[i] = (uint8_t)abs(a[i] - b[i]);
    for (int l = 0; l < alto; l++) {            /* [1 2 1] / 4 horizontal */
        const uint8_t *f = d + l * ANCHO;
        uint8_t *g = t + l * ANCHO;
        g[0] = f[0];
        g[ANCHO - 1] = f[ANCHO - 1];
        for (int x = 1; x < ANCHO - 1; x++)
            g[x] = (uint8_t)((f[x - 1] + 2 * f[x] + f[x + 1]) >> 2);
    }
    int h[256] = { 0 };
    for (int l = 0; l < alto; l++) {            /* y vertical */
        const uint8_t *u = t + (l ? l - 1 : l) * ANCHO, *m = t + l * ANCHO,
                      *p = t + (l + 1 < alto ? l + 1 : l) * ANCHO;
        uint8_t *g = s + l * ANCHO;
        for (int x = 0; x < ANCHO; x++)
            g[x] = (uint8_t)((u[x] + 2 * m[x] + p[x]) >> 2);
        for (int x = 0; x < ANCHO; x += 4)
            h[g[x]]++;
    }
    int suma = 0, mitad = alto * ANCHO / 8, v = 0;
    while (v < 255 && (suma += h[v]) < mitad)
        v++;
    return v;
}

/* Aspereza de cada linea: suma de saltos de brillo entre pixeles a 2 de distancia. */
static void asperezas(const uint8_t *y, int alto, int *a)
{
    for (int l = 0; l < alto; l++) {
        const uint8_t *f = y + l * ANCHO;
        int s = 0;
        for (int x = 2; x < ANCHO; x++)
            s += abs(f[x] - f[x - 2]);
        a[l] = s;
    }
}

static int comparar(const void *a, const void *b)
{
    return *(const int *)a - *(const int *)b;
}

/* Lineas a reemplazar: sin sync o, con nivel 2, mucho mas ruidosas que lo normal. */
static int lineas_malas(int nivel, const Campo *c, const uint8_t *y, uint8_t *mala)
{
    int alto = c->norma->alto, n = 0, a[ALTO_MAX] = { 0 }, orden[ALTO_MAX];
    asperezas(y, alto, a);
    memcpy(orden, a, sizeof(int) * (size_t)alto);
    qsort(orden, (size_t)alto, sizeof(int), comparar);
    int mediana = orden[alto / 2];
    for (int l = 0; l < alto; l++) {
        mala[l] = !c->linea_ok[l] || (nivel >= 2 && a[l] > 2 * mediana + 400);
        n += mala[l];
    }
    return n < alto / 3 ? n : 0;    /* si casi todas fallan no hay nada que rescatar */
}

int ruido_campo(int nivel, const Campo *c, const CampoGuardado *ref, uint8_t *rgb, uint8_t *y)
{
    static uint8_t s[PIXELES], mala[ALTO_MAX];
    int alto = c->norma->alto, rellenadas = 0;
    ruido_brillo(rgb, alto * ANCHO, y);
    if (!nivel)
        return 0;

    int n = lineas_malas(nivel, c, y, mala);
    for (int l = 0; l < alto && n; l++) {
        if (!mala[l])
            continue;
        size_t fila = (size_t)l * ANCHO;
        if (ref) {
            memcpy(rgb + 3 * fila, ref->rgb + 3 * fila, 3 * ANCHO);
            memcpy(y + fila, ref->y + fila, ANCHO);
        } else {                                /* sin campo anterior: la linea de arriba */
            int o = l ? l - 1 : l + 1;
            if (o < alto && !mala[o]) {
                memcpy(rgb + 3 * fila, rgb + 3 * (size_t)o * ANCHO, 3 * ANCHO);
                memcpy(y + fila, y + (size_t)o * ANCHO, ANCHO);
            }
        }
        rellenadas++;
    }
    if (!ref)
        return rellenadas;

    int mediana = ruido_diferencia(y, ref->y, alto, s);
    int m0 = 2 * mediana + 4, m1 = m0 + (2 * mediana > 16 ? 2 * mediana : 16);
    if (m0 > 45)
        m0 = 45;
    int kmax = K_MAX[nivel];
    for (int l = 0; l < alto; l++) {
        if (mala[l] && n)
            continue;                           /* ya vino del campo anterior */
        size_t fila = (size_t)l * ANCHO;
        for (int x = 0; x < ANCHO; x++) {
            int q = s[fila + x];
            int a = q <= m0 ? 256 : q >= m1 ? 0 : (m1 - q) * 256 / (m1 - m0);
            int k = kmax * a >> 8;
            uint8_t *p = rgb + 3 * (fila + (size_t)x);
            const uint8_t *r = ref->rgb + 3 * (fila + (size_t)x);
            for (int ch = 0; ch < 3; ch++)
                p[ch] = (uint8_t)(p[ch] + ((k * (r[ch] - p[ch]) + 128) >> 8));
        }
    }
    ruido_brillo(rgb, alto * ANCHO, y);         /* el brillo guardado es el de la salida */
    return rellenadas;
}

#define SNR_NADA 30.0f          /* dB: desde aca la imagen esta limpia */
#define SNR_SUAVE 20.0f         /* dB: desde aca alcanza la reduccion suave */
#define HISTERESIS 2.0f

int ruido_auto_nivel(int actual, float snr)
{
    float h_nada = actual == 0 ? -HISTERESIS : HISTERESIS;      /* mas dificil entrar que salir */
    float h_suave = actual == 1 ? -HISTERESIS : actual == 2 ? HISTERESIS : 0;
    if (snr >= SNR_NADA + h_nada)
        return 0;
    return snr >= SNR_SUAVE + h_suave ? 1 : 2;
}
