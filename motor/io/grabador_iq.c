#include "grabador_iq.h"

#include <errno.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#include "norma.h"

#define COLA (64u << 20)        /* 2 s de senal: aguanta un disco que se queda dormido */
#define MAX_CORTES 256
#define SUFIJO ".sigmf-data"

static uint8_t *cola;
static size_t libre_desde, ocupado;     /* escritura en cola[libre_desde], datos acumulados */
static size_t lectura;
static pthread_mutex_t candado = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t hay_datos = PTHREAD_COND_INITIALIZER;
static pthread_cond_t hay_lugar = PTHREAD_COND_INITIALIZER;
static pthread_t hilo;
static FILE *archivo;
static char ruta_datos[512], error[256];
static EstadoGrabador estado;
static int bloquear, terminando, hilo_activo;
static uint64_t bytes, esperada;
static uint32_t descartados;
static int corte_pendiente;
static time_t inicio;

static struct { uint64_t muestra; double mhz; } cortes[MAX_CORTES];
static int n_cortes;
static double mhz_actual, mhz_nueva;
static uint64_t frec_desde;
static int frec_pendiente;

static void marcar_corte(void)
{
    if (n_cortes < MAX_CORTES) {
        cortes[n_cortes].muestra = bytes / 2;
        cortes[n_cortes++].mhz = mhz_actual;
    }
}

/* Hilo escritor: saca de la cola y escribe en trozos grandes. */
static void *escribir(void *nada)
{
    pthread_mutex_lock(&candado);
    for (;;) {
        while (!ocupado && !terminando)
            pthread_cond_wait(&hay_datos, &candado);
        if (!ocupado)
            break;
        size_t n = ocupado < COLA - lectura ? ocupado : COLA - lectura;
        if (n > (4u << 20))
            n = 4u << 20;
        size_t desde = lectura;
        pthread_mutex_unlock(&candado);
        size_t escrito = fwrite(cola + desde, 1, n, archivo);
        pthread_mutex_lock(&candado);
        if (escrito < n && estado == GRAB_GRABANDO) {
            snprintf(error, sizeof error, "error al escribir: %s", strerror(errno));
            estado = GRAB_ERROR;
        }
        lectura = (lectura + n) % COLA;
        ocupado -= n;
        pthread_cond_signal(&hay_lugar);
    }
    pthread_mutex_unlock(&candado);
    return nada;
}

int grabador_iniciar(const char *ruta, double mhz, int esperar)
{
    if (estado != GRAB_PARADO)
        grabador_detener();
    error[0] = 0;
    if (!cola && !(cola = malloc(COLA))) {
        snprintf(error, sizeof error, "sin memoria para la grabacion");
        estado = GRAB_ERROR;
        return 0;
    }
    snprintf(ruta_datos, sizeof ruta_datos, "%s", ruta);
    if (!(archivo = fopen(ruta_datos, "wb"))) {
        snprintf(error, sizeof error, "no se puede crear %s: %s", ruta, strerror(errno));
        estado = GRAB_ERROR;
        return 0;
    }
    setvbuf(archivo, NULL, _IOFBF, 1 << 20);
    libre_desde = lectura = ocupado = 0;
    bytes = esperada = 0;
    descartados = 0;
    n_cortes = 0;
    terminando = corte_pendiente = frec_pendiente = 0;
    bloquear = esperar;
    mhz_actual = mhz;
    inicio = time(NULL);
    estado = GRAB_GRABANDO;
    corte_pendiente = 1;    /* el primer bloque abre el primer tramo */
    pthread_create(&hilo, NULL, escribir, NULL);
    hilo_activo = 1;
    return 1;
}

void grabador_frecuencia(double mhz, uint64_t desde)
{
    if (estado != GRAB_GRABANDO)
        return;
    pthread_mutex_lock(&candado);
    mhz_nueva = mhz;
    frec_desde = desde;
    frec_pendiente = 1;
    pthread_mutex_unlock(&candado);
}

void grabador_bloque(const uint8_t *iq, size_t n, uint64_t pos)
{
    if (estado != GRAB_GRABANDO)
        return;
    pthread_mutex_lock(&candado);
    if (frec_pendiente && pos >= frec_desde) {
        mhz_actual = mhz_nueva;
        frec_pendiente = 0;
        corte_pendiente = 1;
    }
    if (bytes && pos != esperada)
        corte_pendiente = 1;
    if (bloquear)
        while (COLA - ocupado < n && estado == GRAB_GRABANDO)
            pthread_cond_wait(&hay_lugar, &candado);
    if (COLA - ocupado < n) {
        descartados++;
        corte_pendiente = 1;
        esperada = pos + n;
        pthread_mutex_unlock(&candado);
        return;
    }
    if (corte_pendiente) {
        marcar_corte();
        corte_pendiente = 0;
    }
    size_t primero = n < COLA - libre_desde ? n : COLA - libre_desde;
    memcpy(cola + libre_desde, iq, primero);
    memcpy(cola, iq + primero, n - primero);
    libre_desde = (libre_desde + n) % COLA;
    ocupado += n;
    bytes += n;
    esperada = pos + n;
    pthread_cond_signal(&hay_datos);
    pthread_mutex_unlock(&candado);
}

static void escribir_meta(void)
{
    char ruta[560];
    size_t l = strlen(ruta_datos), s = strlen(SUFIJO);
    if (l >= s && !strcmp(ruta_datos + l - s, SUFIJO))
        snprintf(ruta, sizeof ruta, "%.*s.sigmf-meta", (int)(l - s), ruta_datos);
    else
        snprintf(ruta, sizeof ruta, "%s.sigmf-meta", ruta_datos);
    FILE *f = fopen(ruta, "w");
    if (!f)
        return;
    struct tm t;
    gmtime_r(&inicio, &t);
    char fecha[40];
    strftime(fecha, sizeof fecha, "%Y-%m-%dT%H:%M:%SZ", &t);
    fprintf(f, "{\n  \"global\": {\n"
               "    \"core:datatype\": \"ci8\",\n"
               "    \"core:sample_rate\": %.0f,\n"
               "    \"core:version\": \"1.0.0\",\n"
               "    \"core:hw\": \"HackRF One\",\n"
               "    \"core:recorder\": \"hackrf-fpv-viewer\",\n"
               "    \"core:description\": \"Analog FPV video, FM, raw IQ\"\n"
               "  },\n  \"captures\": [\n", FS);
    for (int i = 0; i < n_cortes; i++) {
        fprintf(f, "    {\"core:sample_start\": %llu, \"core:frequency\": %.0f",
                (unsigned long long)cortes[i].muestra, cortes[i].mhz * 1e6);
        if (i == 0)
            fprintf(f, ", \"core:datetime\": \"%s\"", fecha);
        fprintf(f, "}%s\n", i + 1 < n_cortes ? "," : "");
    }
    fprintf(f, "  ],\n  \"annotations\": []\n}\n");
    fclose(f);
}

void grabador_detener(void)
{
    if (!hilo_activo)
        return;
    pthread_mutex_lock(&candado);
    terminando = 1;
    pthread_cond_signal(&hay_datos);
    pthread_cond_broadcast(&hay_lugar);
    pthread_mutex_unlock(&candado);
    pthread_join(hilo, NULL);
    hilo_activo = 0;
    fclose(archivo);
    archivo = NULL;
    if (bytes)
        escribir_meta();
    if (estado == GRAB_GRABANDO)
        estado = GRAB_PARADO;
}

EstadoGrabador grabador_estado(uint64_t *b, uint32_t *d)
{
    pthread_mutex_lock(&candado);
    *b = bytes;
    *d = descartados;
    EstadoGrabador e = estado;
    pthread_mutex_unlock(&candado);
    return e;
}

const char *grabador_error(void)
{
    return error;
}
