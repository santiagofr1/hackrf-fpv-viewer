/* Motor del visor FPV: une radio -> demodulador -> sincronismo -> color. Solo recibe. */
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

#include "color.h"
#include "demod.h"
#include "medidor.h"
#include "norma.h"
#include "protocolo.h"
#include "radio.h"
#include "sincro.h"

#define BLOQUE (2 * BLOQUE_MAX)     /* bytes: 2 ms de senal */

static Ventana ventana;
static Demod demod;

static void informar_nivel(const uint8_t *iq, uint64_t pos)
{
    static uint64_t proximo;
    if (pos < proximo)
        return;
    proximo = pos + BYTES_POR_SEGUNDO / 4;
    long suma = 0, tope = 0, n = 0;
    for (int i = 0; i < BLOQUE; i += 101, n++) {
        int x = abs((int8_t)iq[i]);
        suma += x;
        tope += x >= 127;
    }
    protocolo_estado((float)suma / n, tope * 100 > n);
}

static void dibujar_campos(const Ajustes *a, uint64_t pos)
{
    static uint8_t rgb[ANCHO * ALTO_MAX * 3];
    Campo campo;
    ResultadoSincro r;
    while ((r = sincro_buscar(&ventana, a->norma, &campo)) != SINCRO_FALTAN) {
        if (r == SINCRO_CAMPO && color_dibujar(&ventana, &campo, a->color, rgb)) {
            protocolo_video(campo.norma->tipo, ANCHO, campo.norma->alto, rgb);
            medidor_campo(pos);
        }
        ventana_descartar(&ventana, campo.consumido);
    }
}

int main(int argc, char **argv)
{
    Ajustes a = { .mhz = 5658, .lna = 32, .vga = 22, .norma = NORMA_AUTO, .color = 1 };
    const char *archivo = NULL;
    int rapido = 0, invertir = 0, op;
    while ((op = getopt(argc, argv, "f:l:g:a:ri")) != -1) {
        switch (op) {
        case 'f': a.mhz = atof(optarg); break;
        case 'l': a.lna = atoi(optarg); break;
        case 'g': a.vga = atoi(optarg); break;
        case 'a': archivo = optarg; break;
        case 'r': rapido = 1; break;
        case 'i': invertir = 1; break;
        default:
            fprintf(stderr, "uso: %s [-f MHz] [-l LNA] [-g VGA] [-a archivo [-r]] [-i]\n", argv[0]);
            return 2;
        }
    }
    signal(SIGPIPE, SIG_IGN);
    demod_iniciar(&demod, invertir);
    color_iniciar();
    if (!radio_abrir(archivo, rapido && archivo, a.mhz, a.lna, a.vga)) {
        protocolo_error(radio_error());
        return 1;
    }
    medidor_sintonizado(a.mhz);

    static uint8_t bloque[BLOQUE];
    uint64_t pos = 0, esperada = 0;
    while (!ferror(stdout)) {
        if (!rapido) {
            int cambios = protocolo_ordenes(&a);
            if (cambios & CAMBIO_SALIR)
                break;
            if (cambios & CAMBIO_GANANCIA)
                radio_ganancia(a.lna, a.vga);
            if (cambios & CAMBIO_CANALES)
                medidor_canales(a.canales, a.n_canales);
            if (cambios & (CAMBIO_FREC | CAMBIO_CANALES)) {
                radio_sintonizar(a.mhz);
                medidor_sintonizado(a.mhz);
                demod_reiniciar(&demod, &ventana);
            }
        }

        int r = radio_leer(bloque, BLOQUE, &pos);
        if (r < 0) {
            if (!rapido)
                protocolo_error(radio_error());
            break;
        }
        if (!r)
            continue;

        UsoBloque uso = medidor_bloque(bloque, BLOQUE, pos);
        if (uso != MEDIDOR_OCUPADO) {
            if (uso == MEDIDOR_VOLVIO || pos != esperada)
                demod_reiniciar(&demod, &ventana);
            esperada = pos + BLOQUE;
            informar_nivel(bloque, pos);
            demod_procesar(&demod, (const int8_t *)bloque, BLOQUE_MAX, &ventana);
            dibujar_campos(&a, pos);
        }

        double mhz[MAX_CANALES];
        float db[MAX_CANALES];
        int n = medidor_resultado(mhz, db);
        if (n)
            protocolo_niveles(mhz, db, n);
    }
    radio_cerrar();
    return 0;
}
