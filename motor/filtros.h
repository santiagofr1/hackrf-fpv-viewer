/* Filtros FIR pasabajos. */
#ifndef FILTROS_H
#define FILTROS_H

/* Disena un pasabajos (sinc con ventana de Hamming) de ganancia 1 en continua. */
void filtro_pasabajos(float *h, int taps, double corte_hz);

/* salida[i] = suma h[k] * entrada[i + k]; entrada necesita n + taps - 1 muestras. */
static inline void fir(const float *restrict entrada, float *restrict salida, int n,
                       const float *restrict h, int taps)
{
    for (int i = 0; i < n; i++) {
        float s = 0;
        for (int k = 0; k < taps; k++)
            s += h[k] * entrada[i + k];
        salida[i] = s;
    }
}

#endif
