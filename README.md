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
- Signal quality readout: sync lock, SNR and lost fields, measured by the engine.
  On pure noise it reads 0 lock and no SNR.
- Records what is on screen to mp4 (needs `ffmpeg`) and the raw radio signal as
  IQ with SigMF metadata.
- Remembers frequency, band, video format, gain and color between sessions.
- Headless mode (no window) for scripts, tests and remote use.
- Playback of recorded IQ files (raw `.bin` or SigMF), so it can be tried without a radio.

## Requirements

- HackRF One with a 5.8 GHz antenna
- Linux with `gcc`, `make` and `libhackrf-dev`
- Python 3 with `tkinter` and `Pillow` (`numpy` only for the tests; `tkinter` is not
  needed in headless mode)
- Optional: `ffmpeg`, only for recording video (`sudo apt install ffmpeg`)

On Debian or Ubuntu:

```bash
sudo apt install build-essential libhackrf-dev python3-tk python3-pil python3-numpy
```

## Usage

```bash
python3 visor.py                     # live, on the last channel used (first run: R1, 5658 MHz)
python3 visor.py -f 5732             # start on another frequency (MHz)
python3 visor.py --norma pal         # force PAL (auto, pal, ntsc)
python3 visor.py --archivo take.bin  # play an IQ recording (int8, 16 MS/s)
python3 visor.py --archivo take.sigmf-meta   # or a SigMF recording (ci8, 16 MS/s)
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
| `r` | record video to `grabaciones/` (mp4) |
| `i` | record raw IQ to `grabaciones/` (SigMF) |
| `q` | quit |

The interface text is in Spanish.

### Signal quality

The status bar shows, refreshed twice a second:

- **Enganche** (lock): share of the expected fields that were decoded over the last
  second. With no video it is 0, never a made-up value.
- **Líneas**: share of the lines whose horizontal sync pulse was found where expected.
- **SNR**: sync-to-black amplitude over the noise on the flat tip of the sync pulses,
  in dB. Shown only while there is video to measure. As a rule of thumb, green is
  20 dB or more, amber 12 to 20, red below that.
- **Perdidos**: fields lost since the engine locked on (reset when you tune).

### Recording

- **Video** (`r` or the *Grabar video* button): what is on screen, at 640x480 (4:3),
  encoded to H.264 mp4 by `ffmpeg` at the field rate (50 or 59.94 per second). The
  frame rate is kept constant: if the signal drops out the last frame is repeated, if
  frames arrive too fast the extra ones are dropped. Encoding runs in its own thread
  with a small queue; if `ffmpeg` cannot keep up, frames are dropped instead of making
  the window lag. Without `ffmpeg` the button shows how to install it.
- **IQ** (`i` or the *Grabar IQ* button): the raw radio signal as interleaved int8 I/Q at
  16 MS/s, written by the engine from a separate thread, plus a SigMF `.sigmf-meta`
  (`ci8`, sample rate, center frequency, UTC time, `HackRF One`). It is **32 MB per
  second** (about 1.9 GB per minute); the bar shows time and size while recording and
  refuses to start with under 2 GB free. Channel measurement is paused while recording so
  the frequency stays fixed. If you retune, or blocks are dropped because the disk is
  too slow, a new `captures` segment is added to the metadata.

Files are named `fpv_YYYYmmdd_HHMMSS.*` and go to `grabaciones/` (ignored by git).

### Settings

The last frequency, band, video format, LNA/VGA gain and color setting are saved to
`~/.config/hackrf-fpv-viewer/ajustes.json` (`$XDG_CONFIG_HOME` is respected). A missing
or damaged file, or a bad value in it, falls back to the defaults. Command-line options
(`-f`, `-l`, `-g`, `--norma`, `--sin-color`) win over what is saved, and
`--sin-ajustes` ignores and does not write the file. While playing a file the frequency
and band are not saved. Two options can only be set by editing the file:
`carpeta_grabaciones` (where recordings go) and `crf` (mp4 quality, 0-51, lower is
better and bigger; default 20).

### Headless mode

`--sin-ventana ACCION` runs the engine with no window and without importing `tkinter`,
for tests and remote use (for example over ssh):

```bash
python3 visor.py --sin-ventana medir --banda R      # table of channel levels (R, A, B, E, F or todas)
python3 visor.py --sin-ventana calidad -n 10        # lock / SNR / lost fields, twice a second, for 10 s
python3 visor.py --sin-ventana video -n 30          # 30 s to mp4 (needs ffmpeg)
python3 visor.py --sin-ventana iq -n 30 --salida /data    # 30 s of IQ with SigMF metadata
python3 visor.py --sin-ventana fotos -n 5           # 5 consecutive frames as PNG
```

`-n` is seconds (or frames for `fotos`), `--salida` the destination folder. The exit code
is 0 on success, 1 if no video or the engine failed, 2 for a bad option and 3 if
`ffmpeg` is missing. Frequency, gain and the other options work as in the window.

## How it works

```
HackRF ─► radio ─► demod ─► sincro ─► color ─► protocolo ─► Python window
            │                                      ▲
            └──────────► medidor (channel levels) ─┘
```

| File | Responsibility |
|---|---|
| `motor/io/radio.c` | IQ samples from the HackRF (or a file) into a ring buffer |
| `motor/dsp/demod.c` | FM demodulation into composite video |
| `motor/dsp/sincro.c` | finds fields and lines, detects PAL/NTSC |
| `motor/dsp/color.c` | turns lines into RGB pixels (PAL/NTSC color decoding) |
| `motor/dsp/calidad.c` | sync lock, SNR and lost fields |
| `motor/dsp/filtros.c`, `motor/dsp/norma.h` | FIR filters and video standard parameters |
| `motor/io/grabador_iq.c` | IQ recording to disk (own thread) and SigMF metadata |
| `motor/io/protocolo.c` | commands in, frames, levels, quality and recording status out |
| `motor/medidor.c` | measures every channel by hopping briefly |
| `motor/main.c` | wires the layers together |
| `app/nucleo/motor.py` | builds, starts and talks to the engine |
| `app/nucleo/ajustes.py` | saved settings |
| `app/nucleo/canales.py` | channel table |
| `app/grabacion/mp4.py` | video recording through `ffmpeg` |
| `app/grabacion/sigmf.py` | opening SigMF recordings |
| `app/ui/ventana.py` | main window, wires the interface together |
| `app/ui/video.py`, `app/ui/widgets.py`, `app/ui/tema.py` | video view and status bar, controls, colors and fonts |
| `app/cli.py` | headless mode |

The engine is a separate process. It reads commands on stdin (`frec`,
`ganancia`, `norma`, `color`, `canales`, `grabar_iq`, `salir`) and writes binary messages on
stdout; the format is documented in `motor/io/protocolo.h`.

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
python3 tests/test_motor.py     # decoding
python3 tests/test_fase1.py     # quality, recording, settings, headless mode (about a minute)
```

They generate synthetic PAL and NTSC color bars, modulate them in FM and check
the decoded colors, with and without noise, and that pure noise yields no video, no
lock and no SNR. They also check that an IQ recording plays back identically, that
video recording keeps its timing (with a fake `ffmpeg`), the settings file and the
headless mode. No radio is needed.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
