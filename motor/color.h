/* Dibuja un campo ya sincronizado como imagen RGB (decodificacion PAL/NTSC). */
#ifndef COLOR_H
#define COLOR_H

#include <stdint.h>

#include "demod.h"
#include "sincro.h"

void color_iniciar(void);
/* rgb: ANCHO * campo->norma->alto * 3 bytes. Devuelve 0 si los niveles no sirven. */
int color_dibujar(const Ventana *w, const Campo *campo, int con_color, uint8_t *rgb);

#endif
