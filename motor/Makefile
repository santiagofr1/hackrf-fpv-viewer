CC = gcc
CFLAGS = -O3 -march=native -ffast-math -Wall -Wextra -std=gnu11
FUENTES = $(wildcard *.c)

fpv_motor: $(FUENTES) $(wildcard *.h)
	$(CC) $(CFLAGS) $(FUENTES) -o $@ -lhackrf -lm -lpthread

clean:
	rm -f fpv_motor
