# HackRF FPV Viewer

Watch analog 5.8 GHz FPV video live on your computer with a HackRF One:
PAL or NTSC, in color, with signal strength shown for every channel.
Receive only, nothing is ever transmitted.

![Live picture from a real drone on R1, waterfall of the tuned window below, channel list on the right](docs/screenshot.jpg)

## Features

- Live color video, PAL or NTSC, detected automatically or forced by hand.
- Channel panel for bands R, A, B, E and F, with each channel's level in dB
  above the noise floor. Channels with a signal are shown in green.
- Low latency: about 17 ms from the end of a field to the screen, measured.
  The signal processing is written in C; the window is Python/Tkinter.
- Large waterfall under the video, always on, in two views: the tuned window (±10 MHz) or the
  whole band, with the tuned frequency and the standard channels marked.
- Automatic band scanner: while there is no video it scans 5620–5960 MHz every few seconds,
  finds FM video carriers anywhere (not only on the standard channels) and marks them on the
  band waterfall; click one to tune it. It never interrupts a picture.
- AFC, always on: follows the carrier when a cheap VTX drifts (up to ±2 MHz) by correcting the
  signal digitally, without retuning.
- Full frames, always: each field is woven with the previous one into a full-height picture,
  with motion detection so moving edges do not comb. It adds no delay.
- Automatic noise reduction: the engine measures the SNR and applies none, light or strong
  temporal averaging by itself (steered by a motion detector, plus filling of lines whose sync
  was lost). A clean picture is left alone.
- FM audio from the sound subcarrier, always on and automatic: the engine tries 6.5, 6.0 and 5.5
  MHz until it finds one, and plays nothing (no hiss) when there is none. Played through
  `pw-play` or `aplay` with small buffers.
- Signal quality readout: sync lock, SNR and lost fields, measured by the engine.
  On pure noise it reads 0 lock and no SNR.
- Records what is on screen to mp4 (needs `ffmpeg`). Raw IQ recording with SigMF metadata is
  available in headless mode.
- Remembers frequency, band, video format and gain between sessions.
- Headless mode (no window) for scripts, tests and remote use.
- Playback of recorded IQ files (raw `.bin` or SigMF), so it can be tried without a radio.

## Requirements

- HackRF One with a 5.8 GHz antenna
- Linux with `gcc`, `make` and `libhackrf-dev`
- Python 3 with `tkinter` and `Pillow` (`numpy` only for the tests; `tkinter` is not
  needed in headless mode)
- Optional: `ffmpeg`, only for recording video (`sudo apt install ffmpeg`); `pw-play` (PipeWire)
  or `aplay` (ALSA), only for listening to the audio

On Debian or Ubuntu:

```bash
sudo apt install build-essential libhackrf-dev python3-tk python3-pil python3-numpy
```

## Usage

```bash
python3 visor.py                     # live, on the last channel used (first run: R1, 5658 MHz)
python3 visor.py -f 5732             # start on another frequency (MHz)
python3 visor.py --norma pal         # force PAL (auto, pal, ntsc)
python3 visor.py --sin-afc           # AFC off (for tests; it is always on in the window)
python3 visor.py --sin-amp           # HackRF RF amplifier off (on by default; for a drone close enough to saturate)
python3 visor.py --filtro 5.5        # IQ filter before the FM demodulator, MHz each side (2-9.5, default 7), for tests
python3 visor.py --ruido fuerte      # force the noise reduction (nada, suave, fuerte; default auto), for tests
python3 visor.py --deint bob         # picture mode (campo, bob, cuadro; default cuadro), for tests
python3 visor.py --subportadora 6.0  # fix the sound subcarrier instead of searching (6.5, 6.0, 5.5)
python3 visor.py --sin-color         # black and white, for tests (--deenfasis: video de-emphasis)
python3 visor.py --archivo take.bin  # play an IQ recording (int8, 20 MS/s)
python3 visor.py --archivo take.sigmf-meta   # or a SigMF recording (ci8, 20 MS/s)
```

The C engine is compiled automatically on first start (or with `make -C motor`).
Close other programs that use the HackRF (SDR++, GQRX) first.

| Key | Action |
|---|---|
| `1`–`8` | channel of the selected band |
| Left / Right | fine tuning, 1 MHz steps |
| Up / Down | gain |
| `s` | save a snapshot to `capturas/` |
| `r` | record video to `grabaciones/` (mp4) |
| `q` | quit |

The interface is in English. The picture mode (full frames), color, noise reduction, audio, AFC,
band scanning and the waterfall are automatic and have no controls; the command-line options above are for tests.

### Picture: fields, frames and noise

Analog video is interlaced: every 1/50 s (or 1/59.94 s) the receiver gets half of the lines.
The engine knows which half it is from the sync: the long vertical sync pulses start at half a
line from the line grid in the top field and on the grid in the bottom one. The window always
shows **Cuadro** (`--deint cuadro`, the default); the other modes stay in the engine for tests:

- **Campo** (`--deint campo`): the field as decoded, 288 (PAL) or 240 (NTSC) lines. The fastest;
  nothing extra is computed.
- **Bob** (`--deint bob`): every field at full height (576 or 480 lines). Its lines go to their
  own rows and the rows in between are the average of their neighbours, so a still picture does
  not bounce.
- **Cuadro**: the current field plus the previous one woven into a full 576/480-line frame.
  Where something moved between fields (measured as the brightness difference with the field
  before, the one with the same parity, widened by a few pixels) the missing rows are
  interpolated from the current field instead, so there is no combing. The motion thresholds
  follow the noise level measured on the picture. Without a previous field (first field, a
  lost field) it falls back to Bob. It was checked on a real drone.

All three show one picture per field, as fast as the field arrives. Weaving uses only past
fields, so it adds **no delay** (a deinterlacer that looked at the next field would add one
field, 20 ms; this one never does). What it does cost is CPU: about +0.2 ms per field for Bob and
+0.9 ms for Cuadro in the engine, and 0.5 to 2 ms more in the window to scale the taller image.

**Noise reduction** averages every pixel with the same pixel of the previous field of the same
parity, `out = cur + k (prev - cur)`, with `k` going from 0.5 (Suave) or 0.8 (Fuerte) in still areas
down to 0 where the difference is large (motion). Moving objects therefore stay sharp and leave
no trail. On static bars with synthetic noise (std of the flat colour areas, and PSNR against the
ideal bars): at noise 0.25 the std goes 25.7 -> 14.9 (Suave) -> 9.3 (Fuerte) and the PSNR 18.6 ->
22.2 -> 24.4 dB; at 0.30, 30.8 -> 18.0 -> 11.5 and 17.0 -> 20.5 -> 22.6 dB. Lines whose horizontal
sync was not found (and, in Fuerte, lines much rougher than the rest, as FM click noise makes
them) are replaced with the same line of the previous field. It costs about 0.5 ms per field and
no delay. A new scene takes about 5 fields to settle in Fuerte. Below a noise of about 0.33 the
engine loses sync most of the time, and no averaging can help with that.

The level is chosen **automatically** (`--ruido auto`, the default; `nada`, `suave` and `fuerte`
force it, for tests). The engine takes the SNR it already measures on the sync tips (the one in
the status bar), smooths it, and picks: 30 dB or more **Nada**, 20 to 30 dB **Suave**, below 20 dB
**Fuerte**. To avoid flicker at the edges the thresholds move 2 dB towards the current level
(Nada is kept down to 28 dB and left only above 32; Fuerte is left only above 22), and the level
changes at most once every 2 s. The first measurement after tuning is applied at once. The
thresholds were calibrated on the synthetic signal of `tests/senal.py`: noise 0.03 reads 35 dB
(a clean real drone reads 36 to 38 dB), 0.06 reads 29 dB, 0.1 reads 25 dB, 0.2 reads 19 dB and
0.25 reads 17 dB, so a clean picture stays untouched, a visibly grainy one (0.1) gets Suave and
a very noisy one (0.25 and up) gets Fuerte. `--sin-ventana calidad` shows the level in use.

**Video de-emphasis** (`--deenfasis`, off, no control in the window) puts a gentle shelf on the
demodulated signal (-6 dB above 2 MHz, flat below 1 MHz). Some VTXs pre-emphasise the video so
the noise hurts less, and then this is the right thing to do; with one that does not, it only
softens the picture a little. On a pre-emphasised synthetic signal it lowers the error against
the ideal bars (6.4 -> 5.5 rms clean, 17.6 -> 15.2 with noise 0.2) and sync and colour are
intact. Cost: about +0.5 ms per field.

### Audio

Many analog VTXs put FM sound on a subcarrier 6.5 MHz (sometimes 6.0 or 5.5) above the video
carrier, so it is in the demodulated composite signal next to the picture. The audio is always
on and has no controls. The engine looks for the subcarrier by itself: it starts at 6.5 MHz and,
if the carrier is not detected for about a second, tries 6.0 and then 5.5, and stays on the one
it finds (it searches again if that one is lost for a second). With no subcarrier at all nothing
is played. `--subportadora 6.0` (or 6.5, 5.5) fixes it instead. The engine, per 2 ms block:
mixes the composite down by the subcarrier frequency and sums 16 samples (1.25 MS/s), filters
the channel to ±100 kHz and decimates to 250 kS/s, takes the FM discriminator, applies the
de-emphasis (50 µs for PAL, 75 µs for NTSC), filters at 15 kHz and resamples to 48 kHz with
cubic interpolation. Full scale is a deviation of ±75 kHz. The result is 16-bit mono PCM, sent
to the window as `U` messages and played with `pw-play` (or `aplay`) with a 30 ms buffer; the
pipe to the player is also made small and old chunks are dropped if the player falls behind, so
the delay stays at about 50 ms at most. It costs about 0.25 ms per field. The video is
unaffected. Without `pw-play` or `aplay` the window says so once and goes on without sound.

**Does the subcarrier survive the filters?** Yes, no change was needed. The IQ low-pass in the
demodulator (31 taps, 7 MHz) attenuates 5.5 and 6.0 MHz by less than 0.05 dB and 6.5 MHz by
0.9 dB; the HackRF baseband filter is set to 15 MHz. The AFC centres the carrier before that
filter, so the sidebands are not pushed into its slope. What limits the audio is FM noise,
which grows with frequency, so a weak signal loses its sound before its picture.

**Squelch**: without a subcarrier the output is digital silence, not hiss, and the window does
not even send it to the player. The engine opens the gate when the power in the ±100 kHz
channel is at least 3.5 times the noise measured around it and the envelope is steady (a
carrier, not noise), and closes it below 2.2 times. The squelch needs a decent subcarrier: with
noise 0.1 on the IQ, one of 8 IRE (±320 kHz of carrier deviation) stays muted and 15 IRE plays;
at noise 0.2, 15 IRE opens only about half of the time. Listening to the wrong subcarrier is
silent too, which is why the search moves on.

### Waterfall panel

Under the video, always visible: about 28 % of the height of the left column (the video shrinks
to make room and stays 4:3). The *Window* / *Band* selector at its top right chooses the view:

- **Window**: what the radio sees around the tuned frequency, ±10 MHz, as a waterfall (newest at
  the top, colour = level above the noise floor) with the frequency axis under it. The dashed
  line is the tuned frequency; the names above are the standard channels that fall in the
  window. It
  costs nothing on the radio (no retuning): the engine computes a 1024-point FFT (Hann window,
  28 averaged per spectrum, about 17 spectra per second) from the same samples it demodulates.
  The DC spike of the HackRF is removed before the FFT.
- **Band**: the whole band (5620–5960 MHz) as a live waterfall, about 4 rows per second, built
  without ever interrupting the video: the tuned window comes from the live spectrum, every
  other channel from the spectrum the engine takes at each channel-level hop, and with no video
  the automatic band scans fill everything in. Parts not measured yet stay dark, and older data
  fades slightly. The colour scale follows the noise floor, so noise stays dark and a video
  carrier stands out. The tuned carrier and the signals found by the latest scan are marked with
  their frequency; click a found signal to tune it (the window never tunes by itself).

![Band view while watching: the drone on R1 stands out, the other channels are measured between frames](docs/band.jpg)

### Band scanner

When there has been no video for 4 seconds the window scans by itself and repeats every 3.5
seconds for as long as there is no video. It hops across 5620–5960 MHz in 12 MHz steps,
measures the spectrum at each hop and builds the band profile (29 hops, about half a second
to a second). It never does that while there is video (the engine refuses too), and tuning a
channel postpones the next scan by 8 seconds so the new signal can lock. Headless, `--sin-ventana
escanear` runs one scan and prints the table. The scan is refused while IQ is being recorded
(headless), and tuning something cuts it short.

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
the 7 MHz filter. With AFC on (always, in the window; `--sin-afc` turns it off for tests) the engine measures,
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

- **Video** (`r` or the *Grabar video* button): what is on screen (full frames, scaled
  to 640x480, 4:3), encoded to H.264 mp4 by `ffmpeg` at the field rate (50 or 59.94 per second).
  The audio is saved apart and added as an AAC track when the recording ends (only
  if a subcarrier was detected at some point); the start of the audio is aligned to the first
  frame to within a few tens of ms, and a recording where audio and video drift apart is
  possible on a slow disk. If adding it fails the video is kept without sound and the window says so. The
  frame rate is kept constant: if the signal drops out the last frame is repeated, if
  frames arrive too fast the extra ones are dropped. Encoding runs in its own thread
  with a small queue; if `ffmpeg` cannot keep up, frames are dropped instead of making
  the window lag. Without `ffmpeg` the button shows how to install it.
- **IQ** (headless only, `--sin-ventana iq`; no button in the window): the raw radio signal as
  interleaved int8 I/Q at 20 MS/s, written by the engine from a separate thread, plus a SigMF
  `.sigmf-meta` (`ci8`, sample rate, center frequency, UTC time, `HackRF One`). It is **40 MB per
  second** (about 2.4 GB per minute). Channel measurement is paused while recording so the
  frequency stays fixed. If you retune, or blocks are dropped because the disk is too slow, a
  new `captures` segment is added to the metadata.

Files are named `fpv_YYYYmmdd_HHMMSS.*` and go to `grabaciones/` (ignored by git).

### Settings

The last frequency, band, video format, LNA/VGA gain are saved to
`~/.config/hackrf-fpv-viewer/ajustes.json` (`$XDG_CONFIG_HOME` is respected). A missing
or damaged file, or a bad value in it, falls back to the defaults. Settings written by older
versions (`deint`, `ruido`, `audio`, `subportadora`, `deenfasis`, `color`, `afc`, `espectro`) are ignored and dropped
the next time the file is saved. Command-line options (`-f`, `-l`, `-g`, `--norma`) win over what is saved, and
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
python3 visor.py --sin-ventana fotos -n 5           # 5 consecutive frames as PNG (--deint, --ruido apply)
python3 visor.py --sin-ventana audio -n 5 --salida x.wav   # 5 s of the sound subcarrier as WAV (48 kHz mono)
python3 visor.py --sin-ventana escanear             # scan the band and list the signals found
```

`calidad` also prints the noise reduction in use and the AFC offset in kHz (`--sin-afc` turns the AFC off). `-n` is seconds (or frames for `fotos`), `--salida` the destination folder. The exit code
is 0 on success, 1 if no video or the engine failed, 2 for a bad option and 3 if
`ffmpeg` is missing. Frequency, gain and the other options work as in the window.

## How it works

```
HackRF ─► radio ─► demod ─► sincro ─► color ─► cuadro ─► protocolo ─► Python window
            │        ▲  │ └─► audio ─────────────────────────▲              ▲
            │        └── afc (mixes the IQ)       ruido ─┘ (inside cuadro)   │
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
| `motor/dsp/cuadro.c` | field parity, Bob and motion-adaptive weave into 576/480-line frames |
| `motor/dsp/ruido.c` | temporal noise reduction, motion measure, filling of lost lines |
| `motor/dsp/audio.c` | FM sound subcarrier: mixer, discriminator, de-emphasis, 48 kHz PCM, squelch |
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
| `app/nucleo/audio.py` | plays the engine's PCM with `pw-play` or `aplay` (small buffers) |
| `app/grabacion/mp4.py` | video recording through `ffmpeg`, with the audio track |
| `app/grabacion/sigmf.py` | opening SigMF recordings |
| `app/ui/ventana.py` | main window, wires the interface together |
| `app/ui/espectro.py`, `app/ui/cascada.py` | waterfall panel (Window and Band waterfalls, signal markers) |
| `app/ui/escaneo.py` | window part that handles the automatic band scan |
| `app/ui/sonido.py` | window part for the audio (player and subcarrier search request) |
| `app/ui/grabar.py` | window part for video recording |
| `app/ui/video.py`, `app/ui/widgets.py`, `app/ui/tema.py` | video view and status bar, controls, colors and fonts |
| `app/cli.py` | headless mode |

The engine is a separate process. It reads commands on stdin (`frec`,
`ganancia`, `norma`, `color`, `canales`, `grabar_iq`, `espectro 0|1`, `afc 0|1`,
`escanear [auto] [INI FIN PASO]`, `deint 0|1|2`, `ruido 0|1|2|3` (3 = automatic),
`deenfasis 0|1`, `audio 0|1`, `subportadora MHZ|auto`, `salir`) and writes binary messages on stdout; the format is
documented in `motor/io/protocolo.h`. The messages added for the spectrum, the scanner and
the AFC:

- `S` spectrum: mode u8 (0 live, 1 scan hop, 2 end of scan), centre float64 (MHz), index u8,
  total u8, n u16 and n float32 dB relative to full scale. The 1024 bins cover the centre
  ±10 MHz, 19.53 kHz each, bin 512 being the centre. Live spectra are sent only after
  `espectro 1`. Mode 2 has no bins; `index < total` means the scan was cut short, and
  `total = 0` that it was refused (video on screen with `auto`, or IQ being recorded).
- `A` AFC: active u8 and the offset being corrected, float32 Hz, every 0.5 s.
- `V` video now carries the height of the image sent: the field height by default, twice that in
  Bob and Cuadro (576 PAL, 480 NTSC); the width is always 640 and the norm is the field's.
- `Q` quality ends with the noise reduction being applied (0 none, 1 light, 2 strong).
- `U` audio: carrier u8 (1 while the subcarrier is detected, otherwise the PCM is silence), then
  int16 little-endian mono PCM at 48 kHz, up to 100 samples (about 2 ms) per message. Sent only
  after `audio 1`; `subportadora` takes 5.5, 6.0 or 6.5 (rounded to a multiple of 0.5 MHz), or
  `auto` to try them in turn (about 1 s each) until one is detected.
- `escanear auto` is the variant the window uses when there is no video: the engine refuses it
  if a field was decoded in the last second.

On the command line the engine also takes `-A` (AFC on from the start), `-S` (live spectrum
on from the start), `-d 0|1|2`, `-n 0|1|2|3`, `-e` (de-emphasis), `-C` (no color) and
`-U MHZ|auto` (audio on), which are what the tests use since file playback without waits does not read commands, and `-T`, which
prints how long each stage took per field.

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
- Cost of each option (engine time per field, measured on synthetic signals; a field is 20 ms
  of signal) and delay it adds to the 17 ms from the end of a field to the screen:

  | Option | Engine | Window | Added delay |
  |---|---|---|---|
  | Campo | 0 | 0 | 0 |
  | Bob | +0.2 ms | +0.5 to 1.8 ms (taller image) | about +1 to 2 ms |
  | Cuadro (the window's) | +0.9 ms | same | about +1.5 to 3 ms |
  | Ruido Suave / Fuerte (automatic) | +0.5 ms | 0 | about +0.5 ms |
  | Desénfasis | +0.5 ms | 0 | about +0.5 ms |
  | Audio | +0.25 ms | 0 | none for the picture; the sound itself arrives about 30 to 50 ms after the signal |

  The added delay is the sum of the stage timings (engine plus scaling in the window), not a
  camera-to-photodiode measurement. It is processing time only; no option waits for another field.
  Run on its own, without options, the engine still does exactly what it did before (Campo, no
  noise reduction, no audio); the window asks for Cuadro, automatic noise reduction and audio.
- Cuadro assumes the standard line numbering to put the two fields in the right rows; this was
  verified on synthetic signals and on a real drone. If a picture ever looks doubled, start with
  `--deint bob`.
- Audio: the level is fixed (±75 kHz deviation is full scale), there is no volume control in the
  window (use the system's); the subcarrier search takes up to about 2 s after tuning to a
  channel whose sound is on 6.0 or 5.5 MHz; the sound drifts a little against the picture because the radio and
  the sound card have different clocks, which the small buffers keep from growing. Audio is
  untested with a real VTX and the player.
- The picture is clean with a strong signal; FPV goggles still cope better with
  weak ones.

## Tests

```bash
python3 tests/test_motor.py     # decoding
python3 tests/test_fase1.py     # quality, recording, settings, headless mode (about a minute and a half)
python3 tests/test_fase2.py     # FFT, spectrum, scanner, AFC, window in a virtual X server (about a minute)
python3 tests/test_fase3.py     # frames, noise reduction, audio, recording with audio (about a minute and a half)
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

The third suite uses synthetic scenes (thin horizontal lines in alternate fields, a box that
moves 24 px per field, pre-emphasised video, a tone FM-modulated on a subcarrier). It checks that
Cuadro puts every line in its row for PAL and NTSC, that it does not comb on moving edges while
a naive weave does, that the default mode is byte-identical to before, the noise numbers above
(and that nothing trails behind a moving object), that the recovered audio tone is at the right
frequency for each subcarrier, that it is silent without a subcarrier or with the wrong one, the
recording with an audio track (fake `ffmpeg`), the player (fake command: nothing is ever played),
the settings (including that old files still load), the headless `fotos` and `audio`, the automatic
noise level (thresholds, hysteresis, clean and noisy pictures, a clean-to-noisy change) and the
automatic subcarrier search, and the window (no controls for picture, noise, audio or color, the
panel fits at the minimum size).

## License

GPL-3.0-or-later. See [LICENSE](LICENSE).
