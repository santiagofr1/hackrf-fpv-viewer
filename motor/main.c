/* Motor del visor FPV: une radio -> demodulador -> sincronismo -> color. Solo recibe. */
#include <signal.h>
#include <time.h>
#include <stdio.h>
#include <stdlib.h>
#include <unistd.h>

#include "afc.h"
#include "audio.h"
#include "calidad.h"
#include "color.h"
#include "cuadro.h"
#include "demod.h"
#include "escaner.h"
#include "espectro.h"
#include "grabador_iq.h"
#include "medidor.h"
#include "norma.h"
#include "protocolo.h"
#include "radio.h"
#include "ruido.h"
#include "sincro.h"

#define BLOQUE (2 * BLOQUE_MAX)     /* bytes: 2 ms de senal */

static Ventana ventana;
static Demod demod;
static Afc afc;
static Cuadro cuadro;
static Audio *audio;

/* Reduccion de ruido automatica: nivel segun la SNR suavizada, con histeresis (ruido_auto_nivel)
 * y a lo sumo un cambio cada ESPERA_RUIDO informes (0.5 s cada uno). */
#define ESPERA_RUIDO 4
static int ruido_nivel;         /* nivel que se esta aplicando en modo automatico */
static int ruido_espera;
static int ruido_medido;        /* ya hay una SNR suavizada */
static float ruido_snr;

static void ruido_reiniciar(void)
{
    ruido_nivel = ruido_espera = ruido_medido = 0;
}

static void ruido_informe(const Calidad *q)
{
    if (ruido_espera > 0)
        ruido_espera--;
    if (!q->hay_snr)
        return;
    ruido_snr = ruido_medido ? ruido_snr + 0.5f * (q->snr - ruido_snr) : q->snr;
    int nuevo = ruido_auto_nivel(ruido_nivel, ruido_snr);
    if (nuevo != ruido_nivel && (ruido_espera == 0 || !ruido_medido)) {
        ruido_nivel = nuevo;
        ruido_espera = ESPERA_RUIDO;
    }
    ruido_medido = 1;
}

static int ruido_efectivo(const Ajustes *a)
{
    return a->ruido == RUIDO_AUTO ? ruido_nivel : a->ruido;
}

/* Audio: con subportadora 0 (auto) se prueba 6.5, 6.0 y 5.5 MHz hasta que una se detecta; si
 * deja de verse mas de ~1 s, se vuelve a buscar. */
static const double SUBPORTADORAS[] = { 6.5, 6.0, 5.5 };
#define BLOQUES_SIN_PORTADORA 500   /* 1 s: un bloque son 2 ms */
static int sub_auto, sub_indice, sin_portadora;

static void audio_aplicar(const Ajustes *a)
{
    sub_auto = a->subportadora <= 0;
    sin_portadora = 0;
    audio_configurar(audio, a->audio, sub_auto ? SUBPORTADORAS[sub_indice] : a->subportadora);
}

static void audio_buscar(int portadora, const Ajustes *a)
{
    if (!sub_auto || portadora) {
        sin_portadora = 0;
        return;
    }
    if (++sin_portadora >= BLOQUES_SIN_PORTADORA) {
        sub_indice = (sub_indice + 1) % 3;
        sin_portadora = 0;
        audio_configurar(audio, a->audio, SUBPORTADORAS[sub_indice]);
    }
}

/* Tiempos (-T): cuanto tarda cada etapa, para medir el costo de las opciones. */
static int medir_tiempos;
static double t_cuadro, t_campos, t_demod, t_audio;
static long n_campos, n_bloques;

static double ahora_ms(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec * 1e3 + t.tv_nsec * 1e-6;
}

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
        double t0 = medir_tiempos ? ahora_ms() : 0;
        if (r == SINCRO_CAMPO && color_dibujar(&ventana, &campo, a->color, rgb)) {
            calidad_campo(&ventana, &campo);
            afc_campo(&afc, &demod, &ventana, &campo);
            double t1 = medir_tiempos ? ahora_ms() : 0;
            /* muestra IQ (del reloj de la radio) donde termino este campo */
            uint64_t t = pos / 2 + BLOQUE_MAX - (uint64_t)(ventana.nv - campo.consumido);
            int alto;
            const uint8_t *img = cuadro_procesar(&cuadro, a->deint, ruido_efectivo(a), &campo, t, rgb, &alto);
            double t2 = medir_tiempos ? ahora_ms() : 0;
            audio_desenfasis(audio, campo.norma->tipo == NORMA_NTSC ? 75 : 50);
            protocolo_video(campo.norma->tipo, ANCHO, alto, img);
            medidor_campo(pos);
            if (medir_tiempos) {
                t_cuadro += t2 - t1;
                t_campos += ahora_ms() - t0;
                n_campos++;
            }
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
    Ajustes a = { .mhz = 5658, .lna = 32, .vga = 22, .norma = NORMA_AUTO, .color = 1,
                  .subportadora = 6.5 };
    int amp = 1;
    double corte = 7.0;     /* MHz del filtro de IQ */
    const char *archivo = NULL, *grabar = NULL;
    int rapido = 0, invertir = 0, op;
    while ((op = getopt(argc, argv, "f:l:g:a:G:riASd:n:eU:TCP:B:")) != -1) {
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
        case 'd': a.deint = atoi(optarg); break;
        case 'n': a.ruido = atoi(optarg); break;        /* 3 = automatico */
        case 'e': a.deenfasis = 1; break;
        case 'U': a.audio = 1; a.subportadora = atof(optarg); break;    /* 0 o "auto": busca sola */
        case 'C': a.color = 0; break;
        case 'T': medir_tiempos = 1; break;
        case 'P': amp = atoi(optarg); break;            /* amplificador de RF: 1 (por defecto) o 0 */
        case 'B': corte = atof(optarg); break;          /* filtro de IQ, MHz a cada lado (2-9.5) */
        default:
            fprintf(stderr, "uso: %s [-f MHz] [-l LNA] [-g VGA] [-a archivo [-r]] [-G salida.sigmf-data] [-i] [-A] [-S] [-d 0|1|2] [-n 0|1|2|3] [-e] [-U MHz|auto] [-C] [-T] [-P 0|1] [-B MHz]\n", argv[0]);
            return 2;
        }
    }
    signal(SIGPIPE, SIG_IGN);
    if (corte < 2 || corte > 9.5) {
        fprintf(stderr, "-B: entre 2 y 9.5 MHz\n");
        return 2;
    }
    demod_iniciar(&demod, invertir, corte);
    color_iniciar();
    audio = audio_crear();
    audio_aplicar(&a);
    if (!radio_abrir(archivo, rapido && archivo, a.mhz, a.lna, a.vga, amp, corte)) {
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
            if (cambios & CAMBIO_AUDIO)
                audio_aplicar(&a);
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
                ruido_reiniciar();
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
            double t0 = medir_tiempos ? ahora_ms() : 0;
            demod.deenfasis = a.deenfasis;
            demod_procesar(&demod, (const int8_t *)bloque, BLOQUE_MAX, &ventana);
            double t1 = medir_tiempos ? ahora_ms() : 0;
            if (audio_activo(audio)) {
                static int16_t pcm[AUDIO_MAX];
                int portadora, np = audio_procesar(audio, ventana.v + ventana.nv - BLOQUE_MAX,
                                                   BLOQUE_MAX, pcm, &portadora);
                audio_buscar(portadora, &a);
                if (np > 0)
                    protocolo_audio(portadora, pcm, np);
            }
            if (medir_tiempos) {
                t_demod += t1 - t0;
                t_audio += ahora_ms() - t1;
                n_bloques++;
            }
            dibujar_campos(&a, pos);
            Calidad q;
            if (calidad_resultado(&q)) {
                ruido_informe(&q);
                protocolo_calidad(q.lock_campos, q.lock_lineas, q.hay_snr, q.snr, q.perdidos,
                                  ruido_efectivo(&a));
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
    if (medir_tiempos && n_campos && n_bloques)
        fprintf(stderr, "campos %ld: color+cuadro %.3f ms/campo (cuadro %.3f); %ld bloques: demod %.4f ms, audio %.4f ms/bloque\n",
                n_campos, t_campos / n_campos, t_cuadro / n_campos, n_bloques,
                t_demod / n_bloques, t_audio / n_bloques);
    return 0;
}
