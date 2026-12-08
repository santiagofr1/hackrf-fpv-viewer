#include "protocolo.h"

#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

#include "norma.h"

static int orden(char *linea, Ajustes *a)
{
    char *que = strtok(linea, " ");
    if (!que)
        return 0;
    if (!strcmp(que, "salir"))
        return CAMBIO_SALIR;
    if (!strcmp(que, "grabar_iq")) {
        char *ruta = strtok(NULL, "");      /* la ruta puede tener espacios */
        a->grabar_iq = ruta && *ruta;
        snprintf(a->ruta_iq, sizeof a->ruta_iq, "%s", ruta ? ruta : "");
        return CAMBIO_GRABAR;
    }
    if (!strcmp(que, "escanear")) {
        double v[3] = { 0 };
        int n = 0;
        char *t;
        a->esc_auto = 0;
        while ((t = strtok(NULL, " "))) {
            if (!strcmp(t, "auto"))
                a->esc_auto = 1;
            else if (n < 3)
                v[n++] = atof(t);
        }
        a->esc_ini = n == 3 ? v[0] : 5620;
        a->esc_fin = n == 3 ? v[1] : 5960;
        a->esc_paso = n == 3 && v[2] > 0 ? v[2] : 12;
        return CAMBIO_ESCANEAR;
    }
    char *arg = strtok(NULL, " ");
    if (!arg)
        return 0;
    if (!strcmp(que, "espectro"))
        a->espectro = atoi(arg);
    if (!strcmp(que, "afc")) {
        a->afc = atoi(arg);
        return CAMBIO_AFC;
    }
    if (!strcmp(que, "deint"))
        a->deint = atoi(arg);
    if (!strcmp(que, "ruido"))
        a->ruido = atoi(arg);
    if (!strcmp(que, "deenfasis"))
        a->deenfasis = atoi(arg);
    if (!strcmp(que, "audio")) {
        a->audio = atoi(arg);
        return CAMBIO_AUDIO;
    }
    if (!strcmp(que, "subportadora")) {
        a->subportadora = atof(arg);
        return CAMBIO_AUDIO;
    }
    if (!strcmp(que, "frec")) {
        a->mhz = atof(arg);
        return CAMBIO_FREC;
    }
    if (!strcmp(que, "ganancia")) {
        char *vga = strtok(NULL, " ");
        a->lna = atoi(arg);
        a->vga = vga ? atoi(vga) : a->vga;
        return CAMBIO_GANANCIA;
    }
    if (!strcmp(que, "norma"))
        a->norma = !strcmp(arg, "pal") ? NORMA_PAL
                 : !strcmp(arg, "ntsc") ? NORMA_NTSC : NORMA_AUTO;
    if (!strcmp(que, "color"))
        a->color = atoi(arg);
    if (!strcmp(que, "canales")) {
        for (a->n_canales = 0; arg && a->n_canales < MAX_CANALES; arg = strtok(NULL, " "))
            a->canales[a->n_canales++] = atof(arg);
        return CAMBIO_CANALES;
    }
    return 0;
}

int protocolo_ordenes(Ajustes *a)
{
    static char acumulado[1024];
    static size_t largo;
    int cambios = 0;
    struct pollfd p = { .fd = STDIN_FILENO, .events = POLLIN };
    while (poll(&p, 1, 0) > 0) {
        ssize_t n = read(STDIN_FILENO, acumulado + largo, sizeof acumulado - 1 - largo);
        if (n <= 0)
            return cambios | CAMBIO_SALIR;  /* se cerro la interfaz */
        largo += (size_t)n;
        acumulado[largo] = 0;
        char *inicio = acumulado, *fin;
        while ((fin = strchr(inicio, '\n'))) {
            *fin = 0;
            cambios |= orden(inicio, a);
            inicio = fin + 1;
        }
        largo = strlen(inicio);
        memmove(acumulado, inicio, largo);
        if (largo >= sizeof acumulado - 1)
            largo = 0;
    }
    return cambios;
}

static void cabecera(char tipo, uint32_t largo)
{
    fputc(tipo, stdout);
    fwrite(&largo, 4, 1, stdout);
}

void protocolo_video(int norma, int ancho, int alto, const uint8_t *rgb)
{
    uint8_t n = (uint8_t)norma;
    uint16_t w = (uint16_t)ancho, h = (uint16_t)alto;
    size_t pixeles = (size_t)ancho * (size_t)alto * 3;
    cabecera('V', (uint32_t)(5 + pixeles));
    fwrite(&n, 1, 1, stdout);
    fwrite(&w, 2, 1, stdout);
    fwrite(&h, 2, 1, stdout);
    fwrite(rgb, 1, pixeles, stdout);
    fflush(stdout);
}

void protocolo_niveles(const double *mhz, const float *db, int n)
{
    cabecera('N', (uint32_t)(1 + 8 * n));
    fputc(n, stdout);
    for (int i = 0; i < n; i++) {
        float f = (float)mhz[i];
        fwrite(&f, 4, 1, stdout);
        fwrite(&db[i], 4, 1, stdout);
    }
    fflush(stdout);
}

void protocolo_estado(float nivel, int satura)
{
    cabecera('E', 5);
    fwrite(&nivel, 4, 1, stdout);
    fputc(satura, stdout);
    fflush(stdout);
}

void protocolo_calidad(int lock_campos, int lock_lineas, int hay_snr, float snr, unsigned perdidos,
                        int ruido)
{
    uint32_t sin_dato = 0x7fc00000u;    /* NaN, escrito a mano: -ffast-math no lo respeta */
    cabecera('Q', 11);
    fputc(lock_campos, stdout);
    fputc(lock_lineas, stdout);
    if (hay_snr)
        fwrite(&snr, 4, 1, stdout);
    else
        fwrite(&sin_dato, 4, 1, stdout);
    uint32_t p = perdidos;
    fwrite(&p, 4, 1, stdout);
    fputc(ruido, stdout);
    fflush(stdout);
}

void protocolo_grabacion(int estado, uint64_t bytes, uint32_t descartados, const char *texto)
{
    cabecera('R', (uint32_t)(13 + strlen(texto)));
    fputc(estado, stdout);
    fwrite(&bytes, 8, 1, stdout);
    fwrite(&descartados, 4, 1, stdout);
    fputs(texto, stdout);
    fflush(stdout);
}

void protocolo_espectro(int modo, double centro, int indice, int total, const float *db, int n)
{
    uint16_t cuantos = (uint16_t)n;
    cabecera('S', (uint32_t)(13 + 4 * n));
    fputc(modo, stdout);
    fwrite(&centro, 8, 1, stdout);
    fputc(indice, stdout);
    fputc(total, stdout);
    fwrite(&cuantos, 2, 1, stdout);
    if (n)
        fwrite(db, 4, (size_t)n, stdout);
    fflush(stdout);
}

void protocolo_afc(int activo, float offset_hz)
{
    cabecera('A', 5);
    fputc(activo, stdout);
    fwrite(&offset_hz, 4, 1, stdout);
    fflush(stdout);
}

void protocolo_audio(int portadora, const int16_t *pcm, int n)
{
    cabecera('U', (uint32_t)(1 + 2 * n));
    fputc(portadora, stdout);
    fwrite(pcm, 2, (size_t)n, stdout);
    fflush(stdout);
}

void protocolo_error(const char *texto)
{
    cabecera('X', (uint32_t)strlen(texto));
    fputs(texto, stdout);
    fflush(stdout);
}
