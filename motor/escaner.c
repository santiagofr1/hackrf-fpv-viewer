#include "escaner.h"

#include <math.h>

#include "espectro.h"
#include "protocolo.h"
#include "salto.h"

static enum { INACTIVO, MIDIENDO, VOLVIENDO } estado;
static double ini, paso, vuelta;
static int total, actual;

int escaner_saltos(double desde, double hasta, double salto)
{
    int n = (int)ceil((hasta - desde) / salto - 1e-9);
    return n < 1 ? 1 : n > 250 ? 250 : n;
}

static double centro(int k)
{
    return ini + paso / 2 + k * paso;
}

void escaner_iniciar(double desde, double hasta, double salto, double regreso)
{
    ini = desde;
    paso = salto;
    vuelta = regreso;
    total = escaner_saltos(desde, hasta, salto);
    actual = 0;
    estado = MIDIENDO;
    salto_ir(centro(0));
}

void escaner_cancelar(void)
{
    if (estado == MIDIENDO)
        protocolo_espectro(PROTO_ESP_FIN, 0, actual, total, NULL, 0);
    estado = INACTIVO;
}

int escaner_activo(void)
{
    return estado != INACTIVO;
}

UsoBloque escaner_bloque(const uint8_t *iq, size_t n, uint64_t pos)
{
    static Espectro e;
    static float db[ESP_N];
    if (estado == INACTIVO)
        return MEDIDOR_VIDEO;
    if (!salto_asentado(pos))
        return MEDIDOR_OCUPADO;
    if (estado == VOLVIENDO) {
        estado = INACTIVO;
        return MEDIDOR_VOLVIO;
    }
    espectro_reiniciar(&e);                 /* todos los segmentos del bloque */
    for (int d = 0; d + ESP_N <= (int)(n / 2); d += ESP_N)
        espectro_segmento(&e, (const int8_t *)iq + 2 * d);
    espectro_db(&e, db);
    protocolo_espectro(PROTO_ESP_SALTO, centro(actual), actual, total, db, ESP_N);
    if (++actual < total) {
        salto_ir(centro(actual));
    } else {
        protocolo_espectro(PROTO_ESP_FIN, 0, actual, total, NULL, 0);
        salto_ir(vuelta);
        estado = VOLVIENDO;
    }
    return MEDIDOR_OCUPADO;
}
