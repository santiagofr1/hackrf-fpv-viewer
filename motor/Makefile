CC = gcc
CFLAGS = -O3 -march=native -ffast-math -Wall -Wextra -std=gnu11 -I. -Idsp -Iio
FUENTES = $(wildcard *.c dsp/*.c io/*.c)
CABECERAS = $(wildcard *.h dsp/*.h io/*.h)

# dsp/: procesamiento de senal | io/: radio, protocolo y disco | raiz: medidor y main

fpv_motor: $(FUENTES) $(CABECERAS)
	$(CC) $(CFLAGS) $(FUENTES) -o $@ -lhackrf -lm -lpthread

clean:
	rm -f fpv_motor
