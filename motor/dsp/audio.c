#include "audio.h"

#include <math.h>
#include <stdlib.h>
#include <string.h>

#include "filtros.h"
#include "norma.h"

#define DEC_A 16                /* 20 MS/s -> 1.25 MS/s: suma de 16 muestras */
#define DEC_B 5                 /* 1.25 MS/s -> 250 kS/s */
#define FS_B (FS / DEC_A / DEC_B)
#define PER 40                  /* periodo del mezclador: 0.5 MHz a 20 MS/s */
#define TAPS_B 63               /* pasabajos de canal: +-100 kHz a 1.25 MS/s */
#define TAPS_AUD 101            /* pasabajos de audio: 15 kHz a 250 kS/s */
#define MAX_A (32768 / DEC_A)
#define MAX_B (MAX_A / DEC_B + 2)
#define DESVIO_MAX 75000.0      /* Hz que corresponden a plena escala */
#define ABRIR 3.5               /* relacion portadora/ruido en el canal (veces) para abrir el squelch */
#define CERRAR 2.2              /* y para cerrarlo */
#define K_ABRIR 0.45            /* variacion de la envolvente: 1 en ruido puro, baja con portadora */
#define K_CERRAR 0.6
#define BLOQUES_MEDIDA 8        /* el squelch decide cada ~16 ms */

struct Audio {
    int activo, periodo;
    float c[2 * PER], s[2 * PER];       /* mezclador, periodo PER muestras (dos vueltas seguidas) */
    int fase;                           /* donde arranca el proximo grupo en c y s */
    float h_b[TAPS_B], h_aud[TAPS_AUD];
    double gan_ruido;                   /* suma h^2 del canal: potencia de un ruido plano */
    float ha_i[TAPS_B - 1 + MAX_A], ha_q[TAPS_B - 1 + MAX_A];
    int resto_b;                        /* a que fase de la decimacion por 5 se esta */
    float ant_i, ant_q;                 /* discriminador */
    float de, de_a;                     /* desenfasis, estado y coeficiente */
    float hist[TAPS_AUD - 1 + MAX_B];
    float sal[4 + MAX_B];               /* ultimas salidas filtradas, para interpolar */
    int n_sal;
    double pos;                         /* donde cae la proxima muestra de 48 kHz en sal */
    double pot_a, pot_b, pot2_b;        /* potencias medias acumuladas, y su cuadrado en el canal */
    long n_pa, n_pb;
    int bloques, abierto;
    float gan;
};

Audio *audio_crear(void)
{
    Audio *a = calloc(1, sizeof *a);
    filtro_pasabajos(a->h_b, TAPS_B, 100e3 * DEC_A);        /* el filtro se disena sobre FS */
    filtro_pasabajos(a->h_aud, TAPS_AUD, 15e3 / FS_B * FS);
    for (int k = 0; k < TAPS_B; k++)
        a->gan_ruido += (double)a->h_b[k] * a->h_b[k];
    audio_desenfasis(a, 50);
    return a;
}

int audio_activo(const Audio *a)
{
    return a->activo;
}

void audio_desenfasis(Audio *a, double us)
{
    a->de_a = (float)(1 - exp(-1 / (FS_B * us * 1e-6)));
}

void audio_configurar(Audio *a, int activo, double mhz)
{
    int m = (int)lround(mhz * 2);               /* multiplos de 0.5 MHz: periodo de PER muestras */
    for (int k = 0; k < 2 * PER; k++) {
        a->c[k] = (float)cos(2 * M_PI * m * k / PER);
        a->s[k] = (float)sin(2 * M_PI * m * k / PER);
    }
    a->fase = 0;
    a->activo = activo;
    a->abierto = 0;
    a->gan = 0;
    a->bloques = 0;
    a->pot_a = a->pot_b = 0;
    a->n_pa = a->n_pb = 0;
    a->pos = 1;
    a->n_sal = 0;
}

int audio_procesar(Audio *a, const float *v, int n, int16_t *pcm, int *portadora)
{
    *portadora = 0;
    if (!a->activo || n % DEC_A || n > 32768)
        return 0;
    int na = n / DEC_A;

    /* 1. a banda base: x * e^(-j 2 pi f t), sumando de a 16 */
    float *ai = a->ha_i + (TAPS_B - 1), *aq = a->ha_q + (TAPS_B - 1);
    for (int g = 0; g < na; g++) {
        const float *x = v + g * DEC_A, *c = a->c + a->fase, *s = a->s + a->fase;
        a->fase = (a->fase + DEC_A) % PER;
        float si = 0, sq = 0;
        for (int k = 0; k < DEC_A; k++) {
            si += x[k] * c[k];
            sq -= x[k] * s[k];
        }
        ai[g] = si;
        aq[g] = sq;
        a->pot_a += (double)si * si + (double)sq * sq;
    }
    a->n_pa += na;

    /* 2. canal de +-100 kHz y decimacion por 5 */
    float demod[MAX_B];
    int nb = 0;
    for (int g = a->resto_b; g < na; g += DEC_B) {
        float si = 0, sq = 0;
        const float *hi = a->ha_i + g, *hq = a->ha_q + g;
        for (int k = 0; k < TAPS_B; k++) {
            si += a->h_b[k] * hi[k];
            sq += a->h_b[k] * hq[k];
        }
        double pz = (double)si * si + (double)sq * sq;
        a->pot_b += pz;
        a->pot2_b += pz * pz;
        a->n_pb++;
        /* 3. discriminador FM y desenfasis */
        float f = atan2f(sq * a->ant_i - si * a->ant_q, si * a->ant_i + sq * a->ant_q);
        a->ant_i = si;
        a->ant_q = sq;
        a->de += a->de_a * (f - a->de);
        demod[nb++] = a->de;
    }
    a->resto_b = (a->resto_b - na) % DEC_B;
    if (a->resto_b < 0)
        a->resto_b += DEC_B;
    memmove(a->ha_i, a->ha_i + na, sizeof(float) * (TAPS_B - 1));
    memmove(a->ha_q, a->ha_q + na, sizeof(float) * (TAPS_B - 1));

    /* 4. pasabajos de 15 kHz */
    memcpy(a->hist + (TAPS_AUD - 1), demod, sizeof(float) * (size_t)nb);
    float *fil = a->sal + a->n_sal;
    for (int i = 0; i < nb; i++) {
        float s = 0;
        for (int k = 0; k < TAPS_AUD; k++)
            s += a->h_aud[k] * a->hist[i + k];
        fil[i] = s;
    }
    memmove(a->hist, a->hist + nb, sizeof(float) * (TAPS_AUD - 1));
    a->n_sal += nb;

    /* 5. a 48 kHz con interpolacion cubica (Catmull-Rom) */
    double paso = FS_B / AUDIO_FS;
    float escala = (float)(32767.0 / (2 * M_PI * DESVIO_MAX / FS_B));
    int salidas = 0;
    while (a->pos + 2 < a->n_sal && salidas < AUDIO_MAX) {
        int i = (int)a->pos;
        float t = (float)(a->pos - i);
        const float *p = a->sal + i - 1;
        float y = 0.5f * ((2 * p[1]) + (-p[0] + p[2]) * t + (2 * p[0] - 5 * p[1] + 4 * p[2] - p[3]) * t * t
                          + (-p[0] + 3 * p[1] - 3 * p[2] + p[3]) * t * t * t);
        pcm[salidas++] = (int16_t)fmaxf(-32767, fminf(32767, y * escala * a->gan));
        a->pos += paso;
    }
    int usados = (int)a->pos - 1 > 0 ? (int)a->pos - 1 : 0;
    if (usados > a->n_sal)
        usados = a->n_sal;
    memmove(a->sal, a->sal + usados, sizeof(float) * (size_t)(a->n_sal - usados));
    a->n_sal -= usados;
    a->pos -= usados;

    /* 6. squelch. Con g = suma h^2 del canal, un ruido plano de densidad N da P_A = N y
     * P_B = g N, y una portadora C suma lo mismo a las dos. Asi N sale de (P_A - P_B)/(1 - g),
     * y la relacion portadora/ruido del canal es P_B / (g N) - 1: es 0 sin subportadora.
     * Ademas la envolvente de una portadora es casi constante y la del ruido no (K). */
    if (++a->bloques >= BLOQUES_MEDIDA) {
        double pa = a->pot_a / a->n_pa, pb = a->n_pb ? a->pot_b / a->n_pb : 0;
        double ruido = (pa - pb) / (1 - a->gan_ruido);
        double cn = ruido > 1e-9 * pa ? pb / (a->gan_ruido * ruido) - 1 : 1e9;
        double k = pb > 0 ? a->pot2_b / a->n_pb / (pb * pb) - 1 : 2;
        a->abierto = a->abierto ? cn > CERRAR && k < K_CERRAR : cn > ABRIR && k < K_ABRIR;
        a->bloques = 0;
        a->pot_a = a->pot_b = a->pot2_b = 0;
        a->n_pa = a->n_pb = 0;
    }
    float objetivo = a->abierto ? 1.0f : 0.0f;
    a->gan += (objetivo - a->gan) * (a->abierto ? 0.3f : 0.15f);   /* rampa corta, sin clics */
    *portadora = a->abierto;
    return salidas;
}
