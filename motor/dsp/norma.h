/* Parametros de las normas de video analogico y constantes de muestreo. */
#ifndef NORMA_H
#define NORMA_H

#define FS 20000000.0       /* muestras IQ por segundo */
#define ANCHO 640           /* pixeles por linea de salida */
#define ALTO_MAX 288

typedef enum { NORMA_AUTO = -1, NORMA_NTSC = 0, NORMA_PAL = 1 } TipoNorma;

typedef struct {
    TipoNorma tipo;
    double linea;           /* muestras por linea */
    double fsc;             /* subportadora de color, Hz */
    int alto;               /* lineas visibles por campo */
    int salto;              /* lineas de borrado tras el sync vertical */
    double ini_us, fin_us;          /* imagen dentro de la linea */
    double burst0_us, burst1_us;    /* burst de color */
    float blanco;           /* (blanco - negro) / (negro - sync) */
    float amp_burst;        /* amplitud del burst respecto del blanco */
} Norma;

static const Norma NORMAS[2] = {
    { NORMA_NTSC, FS / 15734.26, 3579545.0, 240, 16, 9.4, 62.0, 5.6, 7.6, 2.5f, 0.20f },
    { NORMA_PAL,  FS / 15625.0,  4433619.0, 288, 20, 10.5, 62.4, 5.8, 7.7, 7.0f / 3, 0.214f },
};

#endif
