/* Del campo al cuadro: desentrelazado (campo, bob, tejido con movimiento) y reduccion de ruido.
 * Todo usa solo campos pasados, asi que no agrega retardo: el cuadro sale en cuanto termina
 * el campo actual. */
#ifndef CUADRO_H
#define CUADRO_H

#include <stdint.h>

#include "ruido.h"
#include "sincro.h"

typedef enum { DEINT_CAMPO = 0, DEINT_BOB = 1, DEINT_TEJIDO = 2 } ModoDeint;

typedef struct {
    CampoGuardado h[3];     /* ultimos campos de salida, en anillo */
    int ultimo;             /* indice del mas reciente */
} Cuadro;

void cuadro_reiniciar(Cuadro *q);

/* Procesa el campo `rgb` (alto lineas, se modifica) y devuelve la imagen a mostrar; *alto es
 * su altura (alto del campo, o el doble en bob y tejido). `t` = muestra IQ donde termino. */
const uint8_t *cuadro_procesar(Cuadro *q, int deint, int ruido, const Campo *c, uint64_t t,
                               uint8_t *rgb, int *alto);

#endif
