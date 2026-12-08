/* Comunicacion con la interfaz.
 * Entrada (stdin), una orden por linea:
 *   frec MHZ | ganancia LNA VGA | norma auto|pal|ntsc | color 0|1
 *   canales MHZ... | grabar_iq [RUTA] | salir
 *   grabar_iq RUTA empieza a grabar IQ crudo en RUTA (.sigmf-data) y escribe RUTA.sigmf-meta
 *   al terminar; grabar_iq sin ruta corta. Mientras graba no se miden otros canales.
 * Salida (stdout): [tipo:1 byte][largo:uint32][datos]
 *   'V' video:   norma u8, ancho u16, alto u16, pixeles RGB
 *   'N' niveles: cantidad u8, y por canal MHz float32, dB float32
 *   'E' estado:  nivel float32, satura u8
 *   'Q' calidad: (cada 0.5 s de senal procesada, haya video o no)
 *                lock_campos u8 (0-100, % de campos esperados que se decodificaron, ultimo s),
 *                lock_lineas u8 (0-100, % de lineas con su sync horizontal en su lugar),
 *                snr float32 (dB sync-a-negro sobre ruido; NaN si no hay video que medir),
 *                perdidos u32 (campos perdidos desde que engancho; se borra al sintonizar),
 *                ruido u8 (0, 1 o 2: la reduccion de ruido que se esta aplicando; en automatico
 *                la elige el motor segun la SNR)
 *   'R' grabacion IQ: estado u8 (0 parada, 1 grabando, 2 error), bytes u64,
 *                descartados u32 (bloques que no entraron en la cola), texto (el error, si hay).
 *                Se envia al cambiar el estado y cada 0.5 s mientras graba.
 *   'S' espectro: modo u8 (0 vivo, 1 salto del escaner, 2 fin del escaner), centro float64 (MHz),
 *                indice u8, total u8 (saltos hechos / saltos del escaner; 0 en vivo),
 *                n u16, n x float32 dB respecto de plena escala. Son ESP_N=1024 bins que cubren
 *                centro +-8 MHz (15.625 kHz cada uno; el bin n/2 es el centro). En vivo se envia
 *                unas 17 veces por segundo, si se pidio con `espectro 1`. El modo 2 no trae bins
 *                (n = 0); indice < total significa que el escaneo se corto. El modo 3 es el espectro de
 *                un canal que mide el medidor (indice y total 0), una vez por canal y por ronda.
 *   'A' AFC:     activo u8, corrimiento float32 (Hz que se esta corrigiendo), cada 0.5 s
 *   'U' audio:   portadora u8 (1 si se detecta la subportadora; si no el PCM es silencio),
 *                PCM int16 little endian, mono, 48 kHz, unas 96 muestras por mensaje (2 ms de
 *                senal). Solo se envia con `audio 1`, sin interrupciones mientras haya senal.
 *   'X' error:   texto
 * Entrada, ademas: espectro 0|1 | afc 0|1 | escanear [auto] [INI FIN PASO]
 *   deint 0|1|2      cuadro: 0 campo (menor latencia), 1 bob, 2 tejido con movimiento. En 1 y 2 el
 *                    mensaje 'V' trae el doble de lineas (576 en PAL, 480 en NTSC); la norma
 *                    sigue siendo la del campo.
 *   ruido 0|1|2|3    reduccion de ruido temporal: 0 no, 1 suave, 2 fuerte, 3 automatico (suave
 *                    o fuerte segun la SNR medida: >= 30 dB nada, 20-30 suave, < 20 fuerte, con
 *                    histeresis de 2 dB y a lo sumo un cambio cada 2 s)
 *   deenfasis 0|1    estante de desenfasis (-6 dB arriba de 2 MHz) sobre el video demodulado
 *   audio 0|1        audio FM de la subportadora; subportadora MHZ  elige 5.5, 6.0 o 6.5, y
 *                    subportadora auto prueba una tras otra hasta detectarla (1 s cada una)
 *   escanear salta de a PASO MHz entre INI y FIN (default 5620 5960 12), manda un 'S' modo 1 por
 *   salto y uno modo 2 al final, y vuelve a la frecuencia sintonizada. Con `auto` no hace nada
 *   (solo manda el modo 2 vacio) si hubo video en el ultimo segundo; tampoco escanea mientras
 *   se graba IQ. */
#ifndef PROTOCOLO_H
#define PROTOCOLO_H

#include <stdint.h>

#include "medidor.h"

typedef struct {
    double mhz;
    int lna, vga;
    int norma;          /* TipoNorma */
    int color;
    double canales[MAX_CANALES];
    int n_canales;
    int espectro;       /* mandar el espectro en vivo */
    int afc;
    int deint, ruido, deenfasis;
    int audio;
    double subportadora;    /* MHz sobre la portadora de video */
    double esc_ini, esc_fin, esc_paso;
    int esc_auto;
    int grabar_iq;      /* 1 = empezar, 0 = parar */
    char ruta_iq[512];
} Ajustes;

#define CAMBIO_FREC 1
#define CAMBIO_GANANCIA 2
#define CAMBIO_CANALES 4
#define CAMBIO_SALIR 8
#define CAMBIO_GRABAR 16
#define CAMBIO_AFC 32
#define CAMBIO_ESCANEAR 64
#define CAMBIO_AUDIO 128

/* Lee las ordenes pendientes sin bloquear y devuelve que cambio. */
int protocolo_ordenes(Ajustes *a);
void protocolo_video(int norma, int ancho, int alto, const uint8_t *rgb);
void protocolo_niveles(const double *mhz, const float *db, int n);
void protocolo_estado(float nivel, int satura);
void protocolo_calidad(int lock_campos, int lock_lineas, int hay_snr, float snr, unsigned perdidos,
                        int ruido);
void protocolo_grabacion(int estado, uint64_t bytes, uint32_t descartados, const char *texto);
#define PROTO_ESP_VIVO 0
#define PROTO_ESP_SALTO 1
#define PROTO_ESP_FIN 2
#define PROTO_ESP_CANAL 3
void protocolo_espectro(int modo, double centro, int indice, int total, const float *db, int n);
void protocolo_afc(int activo, float offset_hz);
void protocolo_audio(int portadora, const int16_t *pcm, int n);
void protocolo_error(const char *texto);

#endif
