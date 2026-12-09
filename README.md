# ha-local-voice

Local speech-to-text and text-to-speech for Home Assistant, exposed over the
Wyoming protocol. No cloud, no GPU, no API key.

Two ways to run it. **Docker** gets you a working stack in two commands and
covers the default engines only. **Scripts and systemd** install natively and
are the only path to the alternative engines (Qwen3-TTS, NeMo-Speech.cpp).

Measured on an Intel i5-9500T (4 vCPU, 8 GB): 10 seconds of audio transcribed in
614 ms, speech synthesised 2.4x faster than real time.

## Docker: fastest way to run it

Everything needed is in `docker/`. Two images, four services, no systemd, no
root install, no Python on the host.

| Service | Role | Published port |
|---|---|---|
| `asr` | Wyoming STT, onnx-asr + OpenVINO on CPU | `${STT_PORT}` (10300) |
| `tts` | Pocket TTS engine, HTTP only | none, internal 8090 |
| `tts-bridge` | Wyoming TTS, translates Wyoming to the engine | `${TTS_PORT}` (10200) |
| `asr-models` (one-shot) | downloads the Parakeet int8 model into a volume | none |

What the images contain: `ha-local-voice-asr:local`, 809 MB, `python:3.12-slim`
plus `git` and `libgomp1`, onnx-asr 0.10.1, onnxruntime 1.32.0, the OpenVINO
execution provider and the pinned `wyoming-onnx-asr`. `ha-local-voice-tts:local`,
258 MB, `debian:trixie-slim` plus the prebuilt Kyutai binary and a small
virtualenv for the bridge. Both share the same build context, the repository
root. The models stay out of the images, in the `asr-models` (640 MB) and
`hf-cache` (217 MB) volumes; `docker compose down` keeps them.

```sh
git clone https://github.com/jsapede/ha-local-voice.git
cd ha-local-voice/docker
cp .env.example .env          # optional, every value has a default
docker compose up -d --build
python3 ../scripts/selftest.py tcp://127.0.0.1:10200 tcp://127.0.0.1:10300
```

Then point the Home Assistant Wyoming integration at the host on port 10300 for
STT and 10200 for TTS. Configuration is entirely environment based:
`BIND_ADDR` and `STT_PORT`/`TTS_PORT` for the network, `ASR_THREADS`,
`ASR_DEVICE`, `ASR_LOG_LEVEL` for transcription, `TTS_VOICE`, `TTS_LANGUAGE`,
`TTS_LANGUAGE_CODE`, `TTS_MEM_LIMIT`, `TTS_TIMEOUT` for synthesis. The details,
the measured latencies and the known constraints are in
[`docker/README.md`](docker/README.md).

Two things to know before choosing this path:

- **Qwen3-TTS is not containerised.** The alternative synthesis engine is
  installed by a script, not by a Dockerfile; if you want it, use the native
  install below.
- **Do not cap the ASR container with `cpus:`.** Measured: a CFS quota of 2.0
  while ONNX Runtime runs 2 threads costs 45 % of latency. Bound the work with
  `ASR_THREADS` instead.

## What you get

| Role | Model | Runtime | Wyoming port |
|---|---|---|---|
| STT | Parakeet TDT 0.6B v3 (int8) | ONNX Runtime + OpenVINO, CPU | 10300 |
| TTS | Pocket TTS 100M, voice `estelle` | standalone Rust binary, CPU | 10200 |

Both roles are consumed by Home Assistant as two standard Wyoming integrations,
on the same ports whichever way you deploy them. As containers they restart with
the compose stack; as scripts they run as systemd units and start on boot.

Alternatives available in this repository, scripts only: NeMo-Speech.cpp (same
Parakeet model, different runtime) instead of onnx-asr, and Qwen3-TTS (different
model) instead of Pocket TTS.

## Architecture

```
Home Assistant --Wyoming/TCP 10300--> wyoming_asr.py --+--> onnx-asr (Parakeet)
                                                       +--> ONNX Runtime + OpenVINO

Home Assistant --Wyoming/TCP 10200--> wyoming_pocket_tts.py --HTTP--> pocket-tts serve
                                                                      (127.0.0.1:8090)
```

Two protocols are involved. Home Assistant only speaks Wyoming, a TCP event
protocol. Pocket TTS only speaks HTTP. The bridge in the middle translates one
into the other; it is about 160 lines and holds no model.

## Scripts and systemd

Native install, one unit per process. This is the only path to the alternative
engines.

### Requirements

- Debian 13 or Ubuntu 24.04, x86_64
- A CPU exposing AVX2 (`grep -m1 avx2 /proc/cpuinfo`)
- 2 GB of RAM, 1.5 GB of free disk on `/opt`
- Root access
- No GPU, no NPU, no prior Python knowledge

The standard Pocket TTS binary requires AVX2. On an older CPU, take the `-v2`
archive (SSE4.2) from the Pocket TTS releases and set `POCKET_ARCHIVE`
accordingly in `install.sh`.

### Quick start (native)

```sh
git clone https://github.com/jsapede/ha-local-voice.git
cd ha-local-voice
sudo ./install.sh
/opt/ha-voice/venv/bin/python /opt/ha-voice/src/scripts/selftest.py
```

`install.sh` is idempotent: running it again updates without breaking an
existing install. Everything lands under `/opt/ha-voice`.

To install only one half:

```sh
sudo ./install.sh --asr
sudo ./install.sh --tts
```

Expect about 640 MB of download for the transcription model and 24 MB for the
TTS binary; the TTS server fetches its own model from Hugging Face on first
start. A full install takes five to ten minutes on a decent link.

### Home Assistant wiring

1. Settings, Devices and services, Add integration, **Wyoming**
2. Host: this machine's IP, port **10300** for transcription
3. Repeat with port **10200** for synthesis
4. Settings, Voice assistants: attach `stt.onnx_asr` and `tts.pocket_tts` to the
   pipeline you actually use

The Companion app picks its own pipeline in its own settings. Editing a pipeline
in Home Assistant has no effect if the app points at a different one.

Full walkthrough, including the conversation-agent tuning that decides perceived
latency: [`docs/home-assistant.md`](docs/home-assistant.md).

### Verifying (native install)

```sh
/opt/ha-voice/venv/bin/python /opt/ha-voice/src/scripts/selftest.py
```

The script speaks real Wyoming to both services, asks the TTS for a sentence,
feeds the resulting audio back to the STT, and checks that text comes out.
Expected output:

```
tcp://127.0.0.1:10200 : TTS pocket-tts | voice estelle | streaming=False
tcp://127.0.0.1:10300 : ASR onnx-asr | languages en,es,fr,de,bg...
TTS : 3.00 s of audio at 24000 Hz
ASR : "Bonjour, ceci est un test de la chaine vocale locale."
OK: full chain operational
```

`systemctl is-active` is not a verification. A unit can be `active` and serve
nothing.

### Choosing an engine

| Role | Model | Default runtime | Alternative runtime | Wyoming |
|---|---|---|---|---|
| STT | Parakeet TDT 0.6B v3 | onnx-asr + ONNX Runtime/OpenVINO, port 10300 | NeMo-Speech.cpp (ggml, cpu-asr or vulkan-asr) | **none** for the alternative |
| TTS | Pocket TTS 100M | pocket-tts binary, port 10200 | Qwen3-TTS 0.6B (different model) | port 10200, bridge included |

The TTS alternative ships with its Wyoming bridge (`scripts/wyoming_qwen_tts.py`)
and drops into Home Assistant exactly like the default, on the same port.

The STT alternative runs **the same Parakeet TDT 0.6B v3 weights** through a
different runtime. It ships **without** a Wyoming bridge, because the build
produces a command-line binary and an OpenAI-compatible API, not a Wyoming
server. There is no Home Assistant integration path for it as-is.

Neither alternative is installed by default, and for good reason: on the
reference hardware both are slower than the default choice.

#### NeMo-Speech.cpp (alternative runtime, same model)

Same Parakeet TDT 0.6B v3 model, executed by a compiled ggml binary instead of
Python plus ONNX Runtime. Useful to compare runtimes, or on a machine where the
OpenVINO plugin cannot load.

A compiled, Python-free transcription binary:

```sh
sudo ./scripts/build_nemo_asr.sh --list
sudo ./scripts/build_nemo_asr.sh --preset cpu-asr     # AVX2, CPU only
sudo ./scripts/build_nemo_asr.sh --preset vulkan-asr  # any Vulkan GPU
```

It produces a standalone binary. **It does not speak Wyoming**, so Home
Assistant cannot consume it as-is: it is a diagnostic tool or an
OpenAI-compatible API, not a drop-in replacement for the default STT. Measured
at 1 521 ms per 10 seconds of audio, against 614 ms for the default OpenVINO
path.

#### Qwen3-TTS (alternative TTS)

```sh
sudo ./scripts/install_qwen_tts.sh
sudo systemctl disable --now wyoming-pocket-tts   # frees port 10200
```

The best French rendering of everything we tested, and the slowest: a factor of
3 between audio duration and compute time, meaning 13 seconds of work for 4.3
seconds of speech. On a small CPU the dialogue becomes unusable. This script
targets a machine with a recent CPU or a GPU.

Both TTS engines listen on port 10200 and both bridges expose the same Wyoming
service. They are mutually exclusive.

## Performance

Reference hardware: i5-9500T, 4 vCPU, 8 GB, Debian 13, unprivileged LXC, no GPU.

| Measurement | Result |
|---|---|
| STT, 10 s of audio, 2 threads | 614 ms (8.07x real time) |
| STT, short utterance | 535 to 577 ms |
| STT model load | 11.7 s |
| TTS, resident server, `--quantize` | 1 195 ms for 2.92 s of audio (2.44x) |
| TTS, full Wyoming bridge | 1 755 ms for 3.56 s of audio (2.03x) |
| TTS, CLI, cold start | 3 459 ms for 5.84 s of audio (1.69x) |

The detailed tables, the thread sweep, and every rejected alternative are in
[`docs/measurements.md`](docs/measurements.md).

## Hardware acceleration

On the reference i5-9500T and its UHD 630 iGPU, Vulkan and OpenVINO GPU both lose
against the CPU, for transcription and for synthesis alike. **These numbers
predict nothing for another CPU, another iGPU, or a discrete GPU.** They describe
a 2017-era integrated GPU, not a general rule. Vulkan helped for the first few
hundred milliseconds, then lost ground as the audio got longer.

How to measure your own machine, and why the numbers do not transfer:
[`docs/benchmarks-igpu.md`](docs/benchmarks-igpu.md).

## Not covered

**Voice cloning.** Pocket TTS supports it, but the encoder is not shipped for
French in this build. The French catalogue contains a single voice, `estelle`.

**Streaming TTS.** `supports_synthesize_streaming` must stay `False`. With it at
`True`, Home Assistant serves a WAV whose header declares an unknown size, and
the Android Companion app refuses to play it, while the web UI voice test works
fine. See Troubleshooting.

## Repository layout

```
docker/compose.yaml            containerised stack, four services
docker/asr/Dockerfile          STT image
docker/tts/Dockerfile          TTS engine and Wyoming bridge, one image
docker/.env.example            every container variable, with its default
docker/README.md               container details, latencies, constraints
install.sh                     full install, idempotent
docs/agent-install.md         procedure for an agent installing unattended
scripts/wyoming_asr.py         Wyoming STT server
scripts/wyoming_pocket_tts.py  Wyoming bridge to Pocket TTS
scripts/wyoming_qwen_tts.py    Wyoming bridge to Qwen3-TTS (slow option)
scripts/install_qwen_tts.sh    Qwen3-TTS installation
scripts/build_nemo_asr.sh      NeMo-Speech.cpp build (cpu or vulkan)
scripts/selftest.py            end-to-end test of both services
systemd/                       one unit per process
docs/home-assistant.md         Home Assistant side configuration
docs/cookbook.md               recipes: voices, ports, rollback
docs/benchmarks-igpu.md        hardware measurements and method
docs/measurements.md           measurements and design decisions
skills/ha-local-voice/         ready-to-load agent skill
```

## Troubleshooting

**TTS unit dies on `Illegal instruction`.** The standard binary needs AVX2. Use
the `-v2` (SSE4.2) archive and adjust `POCKET_ARCHIVE` in `install.sh`.

**`pthread_setaffinity_np failed ... mask: {3}` while loading the STT model.**
ONNX Runtime cannot place its threads inside an LXC container. The message is
noisy but harmless: the model loads and latency stays as measured. Keep
`ASR_THREADS` at 2, never the vCPU count.

**The dialogue is silent on Android while the voice test works.** Check that
`supports_synthesize_streaming` is `False` in the bridge `Describe` response. At
`True`, Home Assistant hands out a WAV with an unknown-length header and the
Companion app refuses it.

**Nothing works in Home Assistant on the first try.** Read `/api/error_log`
before touching the services. The failure is usually in the conversation agent,
not in the voice chain.

**A Wyoming entry stays `not_loaded`.** The port is closed or the service is
down. Check `journalctl -u wyoming-asr`, `journalctl -u wyoming-pocket-tts`, and
`ss -lntp | grep 103` on the host.

## Documentation

- [`docs/home-assistant.md`](docs/home-assistant.md) - wiring, pipeline, conversation agent
- [`docs/cookbook.md`](docs/cookbook.md) - change voice, move a port, swap engines, roll back
- [`docs/measurements.md`](docs/measurements.md) - numbers and rejected options
- [`docs/benchmarks-igpu.md`](docs/benchmarks-igpu.md) - acceleration results, and how to reproduce them
- [`docs/agent-install.md`](docs/agent-install.md) - unattended install by an automated agent

## Credits and licenses

Code in this repository is MIT (see `LICENSE`). The components it calls keep
their own licenses:

- [onnx-asr](https://github.com/istupakov/onnx-asr) (MIT) and NVIDIA's
  [Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3)
  model (CC-BY-4.0)
- [wyoming-onnx-asr](https://github.com/tboby/wyoming-onnx-asr) (MIT)
- [Pocket TTS](https://github.com/kyutai-labs/pocket-tts) from Kyutai (MIT) and
  its voices, licensed separately on
  [kyutai/tts-voices](https://huggingface.co/kyutai/tts-voices)
- [Qwen3-TTS](https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice)
  (Apache-2.0), through
  [qwentts.cpp](https://github.com/ServeurpersoCom/qwentts.cpp)
- [NeMo-Speech.cpp](https://github.com/NVIDIA/NeMo-Speech.cpp) (Apache-2.0)
