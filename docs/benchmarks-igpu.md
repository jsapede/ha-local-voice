# Hardware accelerators: iGPU measurements and a warning

Every value on this page comes from an i5-9500T with its UHD 630 iGPU, running
Debian 13 inside an unprivileged LXC container. **None of it predicts anything
for another CPU, another iGPU, or a discrete GPU.** A UHD 630 dates from 2017 and
shares system memory; a recent card or an NPU changes the balance entirely. What
follows tells you what to measure, not what to conclude.

## The result, in one sentence

On this hardware, all three accelerators tested lose to the CPU. That is not a
general law, it is a local measurement repeated on two different engines.

## Transcription: NeMo-Speech.cpp

| Backend | Short clip (rtfx) | Long clip (rtfx) | Reading |
|---|---|---|---|
| CPU, AVX2 | 3.71 to 3.87 | same | reference |
| Vulkan (UHD 630) | 2.78 | 2.31 | slower, and the gap grows with length |

The real-time factor is the ratio of audio duration to compute time: the higher,
the faster. Vulkan leads for the first few hundred milliseconds, while buffers
transfer, then falls behind as the stream grows.

## Transcription: ONNX Runtime

| Backend | Result |
|---|---|
| CPU, OpenVINO plugin, int8 | 614 ms for 10 s of audio (factor 8.07) |
| GPU, OpenVINO plugin | compiles, transcribes correctly, stays behind the CPU |

Exposing the GPU device requires installing an Intel legacy driver by hand:
recent drivers dropped Gen9 support. Once installed, the device behaves normally
and returns correct transcriptions. It is simply not faster.

## Synthesis: Qwen3-TTS with Vulkan

| Backend | Time per frame | Real-time factor |
|---|---|---|
| CPU | 110 ms | 3.15 |
| Vulkan (UHD 630) | 197 ms | 5.02 |

An autoregressive decoder chains small, dependent operations. An iGPU lacks the
raw compute to offset the launch cost of each operation. On a discrete GPU the
balance probably flips, but that is not measured here.

## What these figures do not say

They say nothing about a newer CPU, where AVX-512 and a larger cache can close
the gap with a GPU. They say nothing about an NPU, absent from this machine
(`/dev/accel` does not exist). They say nothing about a discrete GPU.

The only numbers that matter for your install are the ones you measure yourself.
Take the same audio file, run both backends, three passes each, and compare
median times. A difference under 15% is not a result, it is noise.

## How to measure on your machine

Transcription, with the binary built by `scripts/build_nemo_asr.sh`:

```sh
nemo-speech bench asr test.wav --model parakeet-tdt --device cpu --repetitions 3 --json
nemo-speech bench asr test.wav --model parakeet-tdt --device vulkan --repetitions 3 --json
```

Read `rtfx` and `latency_ms` from the JSON. Ignore `load_ms`: it depends on the
disk cache and skews the comparison.

Prepare the audio as 16 kHz mono PCM, which both engines expect:

```sh
ffmpeg -i input.ogg -ar 16000 -ac 1 -c:a pcm_s16le test.wav
```

For synthesis, time the HTTP call and divide by the duration of the returned
WAV:

```sh
time curl -s -X POST http://127.0.0.1:8090/tts -F "text=a test sentence" -o out.wav
ffprobe -v error -show_entries format=duration -of csv=p=0 out.wav
```

The quotient gives the real-time factor. Below 1, synthesis is slower than
speech: dialogue becomes painful on any hardware.

## If your GPU wins

Nothing changes on the Home Assistant side: the Wyoming bridge stays identical,
only the engine backend moves. For NeMo-Speech.cpp, pass `--device vulkan`
instead of `--device cpu`. For Qwen3-TTS, replace `--device CPU` with the GPU
backend in `systemd/qwen-tts.service`, then restart it.
