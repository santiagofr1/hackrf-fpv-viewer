#include "radio.h"

#include <libhackrf/hackrf.h>
#include <pthread.h>
#include <stdio.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#define ANILLO (8u << 20)
#define ATRASO_MAX (2u << 20)   /* ~65 ms: si se acumula mas, se tira lo viejo */
#define TRANSFERENCIA 262144

static uint8_t anillo[ANILLO];
static uint64_t escritos, leidos;
static pthread_mutex_t candado = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t hay_datos = PTHREAD_COND_INITIALIZER;
static hackrf_device *placa;
static FILE *fuente;
static int sin_esperas, cerrando;
static pthread_t hilo_archivo;
static char error[160];

static void guardar(const uint8_t *datos, size_t n)
{
    pthread_mutex_lock(&candado);
    size_t i = escritos % ANILLO, primero = n < ANILLO - i ? n : ANILLO - i;
    memcpy(anillo + i, datos, primero);
    memcpy(anillo, datos + primero, n - primero);
    escritos += n;
    pthread_cond_signal(&hay_datos);
    pthread_mutex_unlock(&candado);
}

static int recibir(hackrf_transfer *t)
{
    guardar(t->buffer, (size_t)t->valid_length);
    return 0;
}

/* Reproduce el archivo en bucle a la velocidad real. */
static void *reproducir(void *nada)
{
    static uint8_t bloque[TRANSFERENCIA];
    while (!cerrando) {
        if (fread(bloque, 1, sizeof bloque, fuente) < sizeof bloque) {
            rewind(fuente);
            continue;
        }
        guardar(bloque, sizeof bloque);
        usleep((useconds_t)(1e6 * sizeof bloque / BYTES_POR_SEGUNDO));
    }
    return nada;
}

static int fallo(const char *que, int codigo)
{
    snprintf(error, sizeof error, "%s: %s", que, hackrf_error_name(codigo));
    return 0;
}

int radio_abrir(const char *archivo, int rapido, double mhz, int lna, int vga, int amp, double corte_mhz)
{
    sin_esperas = rapido;
    if (archivo) {
        if (!(fuente = fopen(archivo, "rb"))) {
            snprintf(error, sizeof error, "cannot open %s", archivo);
            return 0;
        }
        if (!sin_esperas)
            pthread_create(&hilo_archivo, NULL, reproducir, NULL);
        return 1;
    }
    int r = hackrf_init();
    if (r == HACKRF_SUCCESS)
        r = hackrf_open(&placa);
    if (r != HACKRF_SUCCESS)
        return fallo("no se puede abrir el HackRF (desconectado o en uso?)", r);
    hackrf_set_sample_rate(placa, BYTES_POR_SEGUNDO / 2);
    /* filtro analogico (ancho total): 15 MHz alcanza para un filtro de IQ de hasta +-7.5 MHz;
     * mas ancho necesita el de 20 MHz, que filtra menos lo que se pliega desde afuera */
    hackrf_set_baseband_filter_bandwidth(placa, corte_mhz <= 7.5 ? 15000000 : 20000000);
    hackrf_set_amp_enable(placa, amp ? 1 : 0);
    radio_ganancia(lna, vga);
    radio_sintonizar(mhz);
    if ((r = hackrf_start_rx(placa, recibir, NULL)) != HACKRF_SUCCESS)
        return fallo("no arranca la recepcion", r);
    return 1;
}

void radio_cerrar(void)
{
    cerrando = 1;
    if (placa) {
        hackrf_stop_rx(placa);
        hackrf_close(placa);
        hackrf_exit();
    }
    if (fuente && !sin_esperas)
        pthread_join(hilo_archivo, NULL);
}

void radio_sintonizar(double mhz)
{
    if (placa)
        hackrf_set_freq(placa, (uint64_t)(mhz * 1e6));
}

void radio_ganancia(int lna, int vga)
{
    if (placa) {
        hackrf_set_lna_gain(placa, (uint32_t)lna);
        hackrf_set_vga_gain(placa, (uint32_t)vga);
    }
}

int radio_leer(uint8_t *destino, size_t n, uint64_t *pos)
{
    if (sin_esperas) {
        if (fread(destino, 1, n, fuente) < n)
            return -1;
        *pos = leidos;
        leidos += n;
        escritos = leidos;
        return 1;
    }
    struct timespec limite;
    clock_gettime(CLOCK_REALTIME, &limite);
    limite.tv_nsec += 50000000;
    if (limite.tv_nsec >= 1000000000) {
        limite.tv_sec++;
        limite.tv_nsec -= 1000000000;
    }
    pthread_mutex_lock(&candado);
    while (escritos - leidos < n)
        if (pthread_cond_timedwait(&hay_datos, &candado, &limite))
            break;
    int hay = escritos - leidos >= n;
    if (hay) {
        if (escritos - leidos > ATRASO_MAX)
            leidos = escritos - n;
        size_t i = leidos % ANILLO, primero = n < ANILLO - i ? n : ANILLO - i;
        memcpy(destino, anillo + i, primero);
        memcpy(destino + primero, anillo, n - primero);
        *pos = leidos;
        leidos += n;
    }
    pthread_mutex_unlock(&candado);
    if (!hay && placa && hackrf_is_streaming(placa) != HACKRF_TRUE) {
        snprintf(error, sizeof error, "the HackRF stopped delivering data");
        return -1;
    }
    return hay;
}

uint64_t radio_recibidos(void)
{
    pthread_mutex_lock(&candado);
    uint64_t n = escritos;
    pthread_mutex_unlock(&candado);
    return n;
}

const char *radio_error(void)
{
    return error;
}
