/* Motor del visor FPV: une radio -> demodulador -> sincronismo -> color. Solo recibe. */
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

#include "afc.h"
#include "calidad.h"
#include "color.h"
#include "demod.h"
#include "escaner.h"
#include "espectro.h"
#include "grabador_iq.h"
#include "medidor.h"
#include "norma.h"
#include "protocolo.h"
#include "radio.h"
#include "sincro.h"

#define BLOQUE (2 * BLOQUE_MAX)     /* bytes: 2 ms de senal */

static Ventana ventana;
static Demod demod;
static Afc afc;

#define BLOQUES_POR_ESPECTRO 28     /* unos 17 espectros por segundo, cada uno promedia 28 FFT */

/* Espectro en vivo de la ventana sintonizada: una FFT por bloque, promediadas. */
static void informar_espectro(const uint8_t *iq, double mhz)
{
    static Espectro e;
    static float db[ESP_N];
    espectro_bloque(&e, (const int8_t *)iq, BLOQUE_MAX);
    if (e.cuenta >= BLOQUES_POR_ESPECTRO) {
        espectro_db(&e, db);
        protocolo_espectro(PROTO_ESP_VIVO, mhz, 0, 0, db, ESP_N);
    }
}

/* Empieza un escaneo de banda, salvo que haya que respetar el video o la grabacion. */
static void iniciar_escaneo(const Ajustes *a, uint64_t pos)
{
    uint64_t bytes;
    uint32_t descartados;
    if ((a->esc_auto && medidor_con_video(pos))
        || grabador_estado(&bytes, &descartados) == GRAB_GRABANDO) {
        protocolo_espectro(PROTO_ESP_FIN, 0, 0, 0, NULL, 0);
        return;
    }
    medidor_sintonizado(a->mhz);        /* deja al medidor quieto */
    escaner_iniciar(a->esc_ini, a->esc_fin, a->esc_paso, a->mhz);
}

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
            calidad_campo(&ventana, &campo);
            afc_campo(&afc, &demod, &ventana, &campo);
            protocolo_video(campo.norma->tipo, ANCHO, campo.norma->alto, rgb);
            medidor_campo(pos);
        }
        ventana_descartar(&ventana, campo.consumido);
    }
}

/* Informa el estado de la grabacion de IQ al cambiar y cada 0.5 s mientras graba. */
static void informar_grabacion(int forzar)
{
    static int antes = GRAB_PARADO;
    uint64_t bytes;
    uint32_t descartados;
    int e = grabador_estado(&bytes, &descartados);
    if (e == GRAB_ERROR && antes == GRAB_GRABANDO)
        grabador_detener();         /* cierra lo grabado hasta el error */
    if (e != GRAB_GRABANDO)
        medidor_pausar(0);
    if (forzar || e != antes || e == GRAB_GRABANDO)
        protocolo_grabacion(e, bytes, descartados, e == GRAB_ERROR ? grabador_error() : "");
    antes = e;
}

int main(int argc, char **argv)
{
    Ajustes a = { .mhz = 5658, .lna = 32, .vga = 22, .norma = NORMA_AUTO, .color = 1 };
    const char *archivo = NULL, *grabar = NULL;
    int rapido = 0, invertir = 0, op;
    while ((op = getopt(argc, argv, "f:l:g:a:G:riAS")) != -1) {
        switch (op) {
        case 'f': a.mhz = atof(optarg); break;
        case 'l': a.lna = atoi(optarg); break;
        case 'g': a.vga = atoi(optarg); break;
        case 'a': archivo = optarg; break;
        case 'G': grabar = optarg; break;
        case 'r': rapido = 1; break;
        case 'i': invertir = 1; break;
        case 'A': afc.activo = 1; break;
        case 'S': a.espectro = 1; break;
        default:
            fprintf(stderr, "uso: %s [-f MHz] [-l LNA] [-g VGA] [-a archivo [-r]] [-G salida.sigmf-data] [-i] [-A] [-S]\n", argv[0]);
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
    if (grabar) {
        medidor_pausar(1);
        grabador_iniciar(grabar, a.mhz, rapido);
        informar_grabacion(1);
    }

    static uint8_t bloque[BLOQUE];
    uint64_t pos = 0, esperada = 0;
    while (!ferror(stdout)) {
        if (!rapido) {
            int cambios = protocolo_ordenes(&a);
            if (cambios & CAMBIO_SALIR)
                break;
            if (cambios & CAMBIO_GRABAR) {
                if (a.grabar_iq && grabador_iniciar(a.ruta_iq, a.mhz, 0))
                    medidor_pausar(1);
                else if (!a.grabar_iq) {
                    grabador_detener();
                    medidor_pausar(0);
                }
                informar_grabacion(1);
            }
            if (cambios & CAMBIO_GANANCIA)
                radio_ganancia(a.lna, a.vga);
            if (cambios & CAMBIO_CANALES)
                medidor_canales(a.canales, a.n_canales);
            if (cambios & CAMBIO_AFC) {
                afc.activo = a.afc;
                if (!afc.activo)
                    afc_reiniciar(&afc, &demod);
            }
            if (cambios & CAMBIO_FREC)
                afc_reiniciar(&afc, &demod);
            if (cambios & (CAMBIO_FREC | CAMBIO_CANALES)) {
                escaner_cancelar();
                radio_sintonizar(a.mhz);
                grabador_frecuencia(a.mhz, radio_recibidos());
                calidad_reiniciar();
                medidor_sintonizado(a.mhz);
                demod_reiniciar(&demod, &ventana);
            }
            if (cambios & CAMBIO_ESCANEAR)
                iniciar_escaneo(&a, pos);
        }

        int r = radio_leer(bloque, BLOQUE, &pos);
        if (r < 0) {
            if (!rapido)
                protocolo_error(radio_error());
            break;
        }
        if (!r)
            continue;

        UsoBloque uso = escaner_activo() ? escaner_bloque(bloque, BLOQUE, pos)
                                         : medidor_bloque(bloque, BLOQUE, pos);
        if (uso != MEDIDOR_OCUPADO) {
            if (uso == MEDIDOR_VOLVIO || pos != esperada)
                demod_reiniciar(&demod, &ventana);
            esperada = pos + BLOQUE;
            grabador_bloque(bloque, BLOQUE, pos);
            calidad_muestras(BLOQUE_MAX);
            informar_nivel(bloque, pos);
            if (a.espectro)
                informar_espectro(bloque, a.mhz);
            demod_procesar(&demod, (const int8_t *)bloque, BLOQUE_MAX, &ventana);
            dibujar_campos(&a, pos);
            Calidad q;
            if (calidad_resultado(&q)) {
                protocolo_calidad(q.lock_campos, q.lock_lineas, q.hay_snr, q.snr, q.perdidos);
                protocolo_afc(afc.activo, (float)afc.offset);
                informar_grabacion(0);
            }
        }

        double mhz[MAX_CANALES];
        float db[MAX_CANALES];
        int n = medidor_resultado(mhz, db);
        if (n)
            protocolo_niveles(mhz, db, n);
    }
    grabador_detener();
    informar_grabacion(0);
    radio_cerrar();
    return 0;
}
