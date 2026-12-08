#include "medidor.h"

#include <math.h>
#include <string.h>

#include "espectro.h"
#include "filtros.h"
#include "protocolo.h"
#include "radio.h"
#include "salto.h"

#define RONDA_S 2.0             /* ronda completa de canales sin video en pantalla */
#define RONDA_VIDEO_S 10.0      /* ronda completa mientras se ve video: menos tirones */
#define MUESTRA 65536           /* bytes que se miden */
#define TAPS 31

static double canal[MAX_CANALES], elegido;
static float potencia[MAX_CANALES], actual;
static int total, turno, lista;
static enum { QUIETO, YENDO, VOLVIENDO } estado;
static uint64_t proximo, ultimo_campo;
static int hubo_campo, en_pausa;

/* Espectro del canal medido (los segmentos del bloque que ya se leyo): la banda en vivo lo usa
 * para mostrar la banda sin cortar el video. Cuesta unas pocas FFT. */
static void informar_canal(const uint8_t *iq, size_t n, double mhz)
{
    static Espectro e;
    static float db[ESP_N];
    espectro_reiniciar(&e);
    for (int d = 0; d + ESP_N <= (int)(n / 2); d += ESP_N)
        espectro_segmento(&e, (const int8_t *)iq + 2 * d);
    espectro_db(&e, db);
    protocolo_espectro(PROTO_ESP_CANAL, mhz, 0, 0, db, ESP_N);
}

void medidor_campo(uint64_t pos)
{
    ultimo_campo = pos;
    hubo_campo = 1;
}

/* Potencia dentro de +-6 MHz de la frecuencia sintonizada. */
static float medir(const uint8_t *datos, size_t n)
{
    static float h[TAPS], x[2][MUESTRA / 2], y[MUESTRA / 2];
    static int listo;
    if (!listo) {
        filtro_pasabajos(h, TAPS, 6.0e6);
        listo = 1;
    }
    int m = (int)((n < MUESTRA ? n : MUESTRA) / 2);
    double suma = 0;
    for (int c = 0; c < 2; c++) {
        float media = 0;
        for (int k = 0; k < m; k++)
            media += x[c][k] = (int8_t)datos[2 * k + c];
        media /= m;
        for (int k = 0; k < m; k++)
            x[c][k] -= media;
        fir(x[c], y, m - TAPS, h, TAPS);
        for (int k = 0; k < m - TAPS; k++)
            suma += y[k] * y[k];
    }
    return (float)(suma / (m - TAPS)) + 1e-6f;
}

void medidor_canales(const double *mhz, int n)
{
    total = n > MAX_CANALES ? MAX_CANALES : n;
    memcpy(canal, mhz, (size_t)total * sizeof *canal);
    memset(potencia, 0, sizeof potencia);
    turno = lista = 0;
}

void medidor_pausar(int pausa)
{
    en_pausa = pausa;
}

void medidor_sintonizado(double mhz)
{
    elegido = mhz;
    actual = 0;
    estado = QUIETO;
}

static void terminar_turno(void)
{
    if (++turno >= total) {
        turno = 0;
        lista = 1;
    }
}

UsoBloque medidor_bloque(const uint8_t *iq, size_t n, uint64_t pos)
{
    if (estado == YENDO) {
        if (!salto_asentado(pos))
            return MEDIDOR_OCUPADO;
        potencia[turno] = medir(iq, n);
        informar_canal(iq, n, canal[turno]);
        salto_ir(elegido);
        estado = VOLVIENDO;
        terminar_turno();
        return MEDIDOR_OCUPADO;
    }
    if (estado == VOLVIENDO) {
        if (!salto_asentado(pos))
            return MEDIDOR_OCUPADO;
        estado = QUIETO;
        return MEDIDOR_VOLVIO;
    }
    if (total && !en_pausa && pos >= proximo) {
        int con_video = medidor_con_video(pos);
        double ronda = con_video ? RONDA_VIDEO_S : RONDA_S;
        proximo = pos + (uint64_t)(ronda / total * BYTES_POR_SEGUNDO);
        if (fabs(canal[turno] - elegido) < 0.5) {   /* el elegido no necesita salto */
            actual = medir(iq, n);
            potencia[turno] = actual;
            terminar_turno();
        } else {
            salto_ir(canal[turno]);
            estado = YENDO;
            return MEDIDOR_OCUPADO;
        }
    }
    return MEDIDOR_VIDEO;
}

int medidor_con_video(uint64_t pos)
{
    return hubo_campo && pos - ultimo_campo < BYTES_POR_SEGUNDO;
}

int medidor_resultado(double *mhz, float *db)
{
    if (!lista)
        return 0;
    lista = 0;
    float piso = INFINITY;      /* el canal mas callado marca el ruido */
    for (int i = 0; i < total; i++)
        if (potencia[i] > 0 && potencia[i] < piso)
            piso = potencia[i];
    for (int i = 0; i < total; i++) {
        mhz[i] = canal[i];
        db[i] = potencia[i] > 0 ? 10 * log10f(potencia[i] / piso) : 0;
    }
    return total;
}
