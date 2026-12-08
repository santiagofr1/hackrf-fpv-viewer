# HackRF FPV Viewer

Watch analog 5.8 GHz FPV video live on your computer with a HackRF One:
PAL or NTSC, in color, with signal strength shown for every channel.
Receive only, nothing is ever transmitted.

![Viewer decoding a PAL test pattern, channel panel on the right](docs/screenshot.png)

## Features

- Live color video, PAL or NTSC, detected automatically or forced by hand.
- Channel panel for bands R, A, B, E and F, with each channel's level in dB
  above the noise floor. Channels with a signal are shown in green.
- Low latency: about 17 ms from the end of a field to the screen, measured.
  The signal processing is written in C; the window is Python/Tkinter.
- Playback of recorded IQ files, so it can be tried without a radio.

## Requirements

- HackRF One with a 5.8 GHz antenna
- Linux with `gcc`, `make` and `libhackrf-dev`
- Python 3 with `tkinter` and `Pillow` (`numpy` only for the tests)

On Debian or Ubuntu:

```bash
sudo apt install build-essential libhackrf-dev python3-tk python3-pil python3-numpy
```

## Usage

```bash
python3 visor.py                     # live, starts on R1 (5658 MHz)
python3 visor.py -f 5732             # start on another frequency (MHz)
python3 visor.py --archivo take.bin  # play an IQ recording (int8, 16 MS/s)
```

The C engine is compiled automatically on first start (or with `make -C motor`).
Close other programs that use the HackRF (SDR++, GQRX) first.

| Key | Action |
|---|---|
| `1`–`8` | channel of the selected band |
| Left / Right | fine tuning, 1 MHz steps |
| Up / Down | gain |
| `c` | color on/off |
| `s` | save a snapshot to `capturas/` |
| `q` | quit |

The interface text is in Spanish.

## How it works

```
HackRF ─► radio ─► demod ─► sincro ─► color ─► protocolo ─► Python window
            │                                      ▲
            └──────────► medidor (channel levels) ─┘
```

| File | Responsibility |
|---|---|
| `motor/radio.c` | IQ samples from the HackRF (or a file) into a ring buffer |
| `motor/demod.c` | FM demodulation into composite video |
| `motor/sincro.c` | finds fields and lines, detects PAL/NTSC |
| `motor/color.c` | turns lines into RGB pixels (PAL/NTSC color decoding) |
| `motor/medidor.c` | measures every channel by hopping briefly |
| `motor/protocolo.c` | commands in, frames and levels out |
| `motor/main.c` | wires the layers together |
| `motor/filtros.c`, `motor/norma.h` | FIR filters and video standard parameters |
| `app/motor.py` | builds, starts and talks to the engine |
| `app/ventana.py` | graphical interface |
| `app/canales.py` | channel table |

The engine is a separate process. It reads commands on stdin (`frec`,
`ganancia`, `norma`, `color`, `canales`, `salir`) and writes binary messages on
stdout; the format is documented in `motor/protocolo.h`.

## Limitations

- The HackRF listens to one frequency at a time, so measuring other channels
  means hopping away for about 12 ms and losing a field or two. With no video
  on screen every channel is measured every 2 s; while watching video, every
  10 s, to keep the picture smooth.
- One field is shown at a time (half vertical resolution, no deinterlacing).
- The picture is clean with a strong signal; FPV goggles still cope better with
  weak ones.

## Tests

```bash
python3 tests/test_motor.py
```

They generate synthetic PAL and NTSC color bars, modulate them in FM and check
the decoded colors, with and without noise, and that pure noise yields no video.
No radio is needed.
