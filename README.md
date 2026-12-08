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
- Live spectrum and waterfall of the tuned window (±8 MHz), with the tuned frequency
  and the standard channels marked.
- Band scanner: finds FM video carriers anywhere in 5620–5960 MHz (not only on the standard
  channels) and lists them with their strength; click one to tune it.
- AFC: follows the carrier when a cheap VTX drifts (up to ±2 MHz) by correcting the signal
  digitally, without retuning.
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
python3 visor.py --sin-afc           # AFC off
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
| `e` | scan the whole band (cuts the video for about a second) |
| `a` | AFC on/off |
| `p` | show or hide the spectrum panel |
| `s` | save a snapshot to `capturas/` |
| `r` | record video to `grabaciones/` (mp4) |
| `i` | record raw IQ to `grabaciones/` (SigMF) |
| `q` | quit |

The interface text is in Spanish.

### Spectrum panel

Under the video, on by default (`p` or the *Espectro* switch, remembered). Two views:

- **Ventana**: what the radio sees around the tuned frequency, ±8 MHz: a line with the level
  in dB above the noise floor, and a waterfall under it (newest at the top). The dashed line is
  the tuned frequency; the small ticks are the standard channels that fall in the window. It
  costs nothing on the radio (no retuning): the engine computes a 1024-point FFT (Hann window,
  28 averaged per spectrum, about 17 spectra per second) from the same samples it demodulates.
  The DC spike of the HackRF is removed before the FFT.
- **Banda**: after a scan, the power profile of the whole band with the signals found
  numbered, and a list below. Click an entry (or its marker) to tune it.

### Band scanner

`e` (or the *Escanear* button) hops across 5620–5960 MHz in 12 MHz steps, measures the
spectrum at each hop and builds the band profile. **The video is interrupted while it runs**
(29 hops, about half a second to a second; the video area says so). It is refused while IQ is
being recorded, and tuning something cuts it short.

When there has been no video for 4 seconds it also scans by itself, at most once every 45 s;
it never does that while there is video (the engine refuses too). A scan only needs a manual
`e` if there is video on screen.

How a signal is told from the rest: the hops are stitched on one grid (each point comes from
the hop it is closest to the centre of; the 7 bins around each hop centre, where the HackRF
DC spike is, are interpolated), smoothed over 2 MHz and compared with the noise floor (20th
percentile of the profile). A peak counts if it is at least 6 dB above the floor and its
width, measured 20 dB below the peak (or 6 dB above the floor, whichever is higher), is at
least 4 MHz. FM video makes a hump 8 to 10 MHz wide; a CW spur or an interference line is
about 2 MHz after smoothing and is dropped. Peaks closer than 12 MHz are one signal. The
reported frequency is the centre of mass of the hump plus a small fixed correction, so it
is within about 1 MHz of the channel; the nearest standard channel is named if it is within
±3 MHz. Detection is in `app/nucleo/escaner.py`, so it can be tested on synthetic profiles.

### AFC

Cheap VTXs drift hundreds of kHz, and 5.8 GHz video needs the carrier near the centre of
the 7 MHz filter. With AFC on (the default, `a` to toggle, remembered) the engine measures,
on every decoded field, the demodulated level of the back porch (the blanking level right
after the sync pulse and burst). That level does not depend on the picture, and a VTX that
is centered puts it at a known frequency (about −1.7 MHz in the demodulator, measured on a real
VTX); the difference is the carrier offset. Taking the median over the field's lines makes
it robust against noise. The error is integrated slowly (15 % per field, at most 150 kHz per
field, so it takes about half a second to lock), limited to ±2 MHz, and corrected by mixing
the IQ with a complex exponential just before the demodulator, so the radio is never
retuned. Fields that did not lock (less than 70 % of the sync pulses in place) are ignored.
Tuning by hand resets the correction. The status bar shows the offset being corrected, in
kHz, and turns amber near the limit.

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
python3 visor.py --sin-ventana escanear             # scan the band and list the signals found
```

`calidad` also prints the AFC offset in kHz (`--sin-afc` turns the AFC off). `-n` is seconds (or frames for `fotos`), `--salida` the destination folder. The exit code
is 0 on success, 1 if no video or the engine failed, 2 for a bad option and 3 if
`ffmpeg` is missing. Frequency, gain and the other options work as in the window.

## How it works

```
HackRF ─► radio ─► demod ─► sincro ─► color ─► protocolo ─► Python window
            │        ▲  │                              ▲
            │        └── afc (mixes the IQ)            │
            ├─► espectro (live FFT) ───────────────────┤
            └─► medidor (channel levels) / escaner ────┘
                          └── both hop through salto
```

| File | Responsibility |
|---|---|
| `motor/io/radio.c` | IQ samples from the HackRF (or a file) into a ring buffer |
| `motor/dsp/demod.c` | FM demodulation into composite video |
| `motor/dsp/sincro.c` | finds fields and lines, detects PAL/NTSC |
| `motor/dsp/color.c` | turns lines into RGB pixels (PAL/NTSC color decoding) |
| `motor/dsp/calidad.c` | sync lock, SNR and lost fields |
| `motor/dsp/espectro.c` | 1024-point radix-2 FFT and averaged power spectrum |
| `motor/dsp/afc.c` | carrier offset estimate from the back porch level, correction loop |
| `motor/dsp/filtros.c`, `motor/dsp/norma.h` | FIR filters and video standard parameters |
| `motor/io/grabador_iq.c` | IQ recording to disk (own thread) and SigMF metadata |
| `motor/io/protocolo.c` | commands in, frames, levels, quality and recording status out |
| `motor/salto.c` | retune and wait for the HackRF to settle (12 ms), shared by the two below |
| `motor/medidor.c` | measures every channel by hopping briefly |
| `motor/escaner.c` | hops across the band and sends one spectrum per hop |
| `motor/main.c` | wires the layers together |
| `app/nucleo/motor.py` | builds, starts and talks to the engine |
| `app/nucleo/ajustes.py` | saved settings |
| `app/nucleo/canales.py` | channel table, nearest channel name |
| `app/nucleo/escaner.py` | band profile from the hop spectra and detection of video carriers |
| `app/grabacion/mp4.py` | video recording through `ffmpeg` |
| `app/grabacion/sigmf.py` | opening SigMF recordings |
| `app/ui/ventana.py` | main window, wires the interface together |
| `app/ui/espectro.py`, `app/ui/cascada.py` | spectrum panel (line, waterfall, band profile, signal list) |
| `app/ui/escaneo.py` | window part that handles scanning, the AFC and panel switches |
| `app/ui/video.py`, `app/ui/widgets.py`, `app/ui/tema.py` | video view and status bar, controls, colors and fonts |
| `app/cli.py` | headless mode |

The engine is a separate process. It reads commands on stdin (`frec`,
`ganancia`, `norma`, `color`, `canales`, `grabar_iq`, `espectro 0|1`, `afc 0|1`,
`escanear [auto] [INI FIN PASO]`, `salir`) and writes binary messages on stdout; the format is
documented in `motor/io/protocolo.h`. The messages added for the spectrum, the scanner and
the AFC:

- `S` spectrum: mode u8 (0 live, 1 scan hop, 2 end of scan), centre float64 (MHz), index u8,
  total u8, n u16 and n float32 dB relative to full scale. The 1024 bins cover the centre
  ±8 MHz, 15.625 kHz each, bin 512 being the centre. Live spectra are sent only after
  `espectro 1`. Mode 2 has no bins; `index < total` means the scan was cut short, and
  `total = 0` that it was refused (video on screen with `auto`, or IQ being recorded).
- `A` AFC: active u8 and the offset being corrected, float32 Hz, every 0.5 s.
- `escanear auto` is the variant the window uses when there is no video: the engine refuses it
  if a field was decoded in the last second.

On the command line the engine also takes `-A` (AFC on from the start) and `-S` (live spectrum
on from the start), which are what the tests use since file playback without waits does not
read commands.

## Limitations

- The HackRF listens to one frequency at a time, so measuring other channels
  means hopping away for about 12 ms and losing a field or two. With no video
  on screen every channel is measured every 2 s; while watching video, every
  10 s, to keep the picture smooth.
- A scan, or a measuring hop, cannot show the video: the single tuner is busy. The scan is
  short on purpose (29 hops of about 15 ms plus the retune time of the radio).
- The AFC assumes the blanking level of a centered VTX (−1.7 MHz in the demodulator). A VTX
  with a very different deviation settles a few hundred kHz off, which is harmless; the scanner's
  centre frequency has the same kind of uncertainty (about 1 MHz).
- One field is shown at a time (half vertical resolution, no deinterlacing).
- The picture is clean with a strong signal; FPV goggles still cope better with
  weak ones.

## Tests

```bash
python3 tests/test_motor.py     # decoding
python3 tests/test_fase1.py     # quality, recording, settings, headless mode (about a minute and a half)
python3 tests/test_fase2.py     # FFT, spectrum, scanner, AFC, window in a virtual X server (about a minute)
```

They generate synthetic PAL and NTSC color bars, modulate them in FM and check
the decoded colors, with and without noise, and that pure noise yields no video, no
lock and no SNR. They also check that an IQ recording plays back identically, that
video recording keeps its timing (with a fake `ffmpeg`), the settings file and the
headless mode. The second suite checks the FFT against numpy, the spectrum messages, the
detection of carriers on synthetic bands (several video carriers, CW spurs and the DC spike),
the scan sequence of the engine, and that the AFC measures and corrects offsets of +700 kHz,
−1.2 MHz and +1.8 MHz (and that without it a −1.2 MHz offset ruins the colors). The window test
needs `xvfb-run` and never opens a window on your screen. No radio is needed.

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
