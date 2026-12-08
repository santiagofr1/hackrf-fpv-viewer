#include "afc.h"

#include <math.h>
#include <stdlib.h>

#define REF_PEDESTAL_HZ (-1.7e6)    /* nivel del borrado con el VTX centrado (medido en vivo) */
#define GANANCIA 0.15               /* parte del error que se corrige por campo (~7 campos) */
#define PASO_MAX 1.5e5              /* Hz maximos de cambio por campo */
#define MIN_LINEAS 0.7              /* fraccion de lineas con sync en su lugar para fiarse */

static int comparar(const void *a, const void *b)
{
    float d = *(const float *)a - *(const float *)b;
    return (d > 0) - (d < 0);
}

void afc_reiniciar(Afc *a, Demod *d)
{
    a->offset = 0;
    demod_desplazar(d, 0);
}

void afc_campo(Afc *a, Demod *d, const Ventana *w, const Campo *c)
{
    if (!a->activo || c->lineas_bien < MIN_LINEAS * c->norma->alto)
        return;
    float nivel[ALTO_MAX];
    int n = 0;
    for (int l = 0; l < c->norma->alto; l++) {
        int p0 = (int)(c->comienzo[l] + 8.2e-6 * FS);
        int p1 = (int)(c->comienzo[l] + 9.2e-6 * FS);
        if (p0 < 0 || p1 >= w->nl)
            continue;
        float s = 0;
        for (int p = p0; p <= p1; p++)
            s += w->luma[p];
        nivel[n++] = s / (float)(p1 - p0 + 1);
    }
    if (n < 100)
        return;
    qsort(nivel, (size_t)n, sizeof *nivel, comparar);
    double hz = nivel[n / 2] * FS / (2 * M_PI);
    double error = hz - REF_PEDESTAL_HZ;        /* lo que falta corregir */
    double paso = (d->invertir ? -GANANCIA : GANANCIA) * error;     /* invertido: v = -fase */
    paso = paso > PASO_MAX ? PASO_MAX : paso < -PASO_MAX ? -PASO_MAX : paso;
    a->offset += paso;
    a->offset = a->offset > AFC_MAX_HZ ? AFC_MAX_HZ : a->offset < -AFC_MAX_HZ ? -AFC_MAX_HZ : a->offset;
    demod_desplazar(d, a->offset);
}
