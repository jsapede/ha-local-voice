# Measurements and design decisions

Every value here was measured on an i5-9500T (4 vCPU, 8 GB, Debian 13,
unprivileged LXC), with no GPU and no NPU. They do not transfer as-is to another
processor.

## Transcription: Parakeet TDT 0.6B v3

10-second clips, int8 quantisation, OpenVINO plugin on CPU, by ONNX Runtime
thread count:

| Threads | Clip 1 | Clip 2 |
|---|---|---|
| 1 | 1 284 ms | 2 880 ms |
| 2 | 707 ms | 1 658 ms |
| 3 | 776 ms | 1 484 ms |
| 4 | 1 043 ms | 1 926 ms |

Two threads give the best latency while leaving two cores to other containers.
Never use the vCPU count: ONNX Runtime fails to place its threads inside an LXC
cgroup and grabs the whole cpuset.

Runtime comparison on the same clip:

| Runtime | Time | Real-time factor |
|---|---|---|
| NeMo-Speech.cpp, CPU | 1 521 ms | 3.7 |
| ONNX Runtime + OpenVINO int8, 2 threads | 614 ms | 8.07 |

Model load takes 11.7 s. In service, on a short utterance: 535, 561 and 577 ms.

### Why OpenVINO on CPU

The plugin does not change the instruction set, it fuses the graph. On CPU it
gives 41% over plain ONNX Runtime beyond 5 seconds of audio, and parity below.
On the iGPU (UHD 630) the GPU device compiles and transcribes correctly but
stays behind the CPU. There is no NPU on this machine; `/dev/accel` is absent.

## Synthesis: Pocket TTS 100M

Same 68-character sentence, voice `estelle`, standard `french` model:

| Configuration | Time | Audio produced | Real-time factor |
|---|---|---|---|
| CLI, no quantisation | 3 459 ms | 5 840 ms | 1.69 |
| CLI, `french_24l` | 13 426 ms | 5 680 ms | 0.42 |
| Resident server, no quantisation | 1 923 ms | 2.92 s | 1.52 |
| Resident server, `--quantize` | 1 195 ms | 2.92 s | 2.44 |
| Full Wyoming bridge | 1 755 ms | 3.56 s | 2.03 |

The `french_24l` variant doubles the layer count and costs four times more per
generation step. By ear it changes no timbre, only prosody detail. Rejected.

Resident mode beats the CLI because the model stays loaded between requests.
That is the whole reason for the systemd units: a binary restarted on every call
pays the load again.

Pocket TTS has no OpenVINO support, the repository does not contain a single
occurrence. Int8 is the only available lever, and it brings 38%.

## What was rejected, and why

**Qwen3-TTS 0.6B.** Best French rendering of the whole test series, but a
real-time factor of 3.0 to 3.2 on this CPU: 13 seconds of compute for 4.3
seconds of audio. Sentence splitting, silence trimming, a fixed breath and two
parallel instances never broke that ceiling; the last idea bought 7% throughput
for twice the memory.

**Piper, Kokoro, Supertonic.** Faster, but rejected on listening: accent and
liaisons judged poor in French. Kokoro ships a single French voice, rated B-,
trained on under 11 hours of audio.

**Soprano and LinnetTTS.** English only. LinnetTTS also does not release the
encoder that turns a recording into a voice.

**Voice conversion (RVC, OpenVoice).** A converter transfers timbre and keeps
the source engine's prosody and pronunciation: the original defects survive the
conversion.

**Vulkan and OpenVINO GPU.** Three converging measurements on this machine:
Vulkan for ASR (rtfx 2.31 against 3.71 on CPU), OpenVINO GPU for ASR, Vulkan for
a TTS decoder (197 ms per frame against 110 on CPU). When all three lose, the
accelerator is not the right lever.

## The Wyoming bridge

Pocket TTS exposes `POST /tts` as multipart and returns a complete WAV at 24 kHz
mono 16-bit. The bridge converts it into Wyoming events: `AudioStart`, 8 KB
`AudioChunk`s, `AudioStop`.

No sentence splitting, unlike what Qwen required: at 2.4x real time the latency
comes from the full generation, not from its scheduling. Splitting would damage
prosody and gain nothing.

`supports_synthesize_streaming` stays `False`. With that flag at `True`, Home
Assistant serves a WAV whose header declares an unknown size. The Android
Companion app then refuses to play it: in logcat, `tts-start` is followed by
`run-end` three milliseconds later, with no `tts-end` and no playback trace. The
web UI voice test keeps working in that configuration, hence the possible
confusion.
