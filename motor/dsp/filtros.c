#include "filtros.h"

#include <math.h>

#include "norma.h"

void filtro_pasabajos(float *h, int taps, double corte_hz)
{
    double fc = corte_hz / FS, suma = 0;
    int m = taps - 1;
    for (int k = 0; k < taps; k++) {
        double x = k - m / 2.0;
        double sinc = x == 0 ? 2 * fc : sin(2 * M_PI * fc * x) / (M_PI * x);
        h[k] = (float)(sinc * (0.54 - 0.46 * cos(2 * M_PI * k / m)));
        suma += h[k];
    }
    for (int k = 0; k < taps; k++)
        h[k] = (float)(h[k] / suma);
}
