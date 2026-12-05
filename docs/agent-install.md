# Unattended install by an agent

This page targets an automated agent that must install, adapt or diagnose this
voice chain without human intervention. Read it before running anything.

## What gets installed, and where

Everything goes under `/opt/ha-voice`. Nothing is written elsewhere except the
systemd units in `/etc/systemd/system` and the distro packages pulled by `apt`.

| Path | Contents |
|---|---|
| `/opt/ha-voice/venv` | Python 3 with onnx-asr, wyoming, onnxruntime |
| `/opt/ha-voice/models` | Parakeet TDT 0.6B v3, 640 MB |
| `/opt/ha-voice/pocket-tts` | Pocket TTS Rust binary |
| `/opt/ha-voice/scripts` | both Wyoming servers and the self-test |
| `/opt/ha-voice/src` | this repository, copied |

## Mandatory pre-flight checks

Run these and stop on any failure. Do not assume, read the output.

```sh
grep -qm1 avx2 /proc/cpuinfo && echo AVX2_OK || echo AVX2_ABSENT
free -m | awk '/Mem:/{print "RAM_MB=" $7}'
df -m /opt 2>/dev/null | awk 'NR==2{print "DISK_FREE_MB=" $4}' || df -m / | awk 'NR==2{print "DISK_FREE_MB=" $4}'
id -u
ss -lntp | grep -E ':10300|:10200|:8090'
```

Thresholds: 1 500 MB free disk, 1 500 MB available RAM, AVX2 present, uid 0. An
occupied port means a previous install is still running: disable it before
continuing, do not kill the process blindly.

## Installation

```sh
cd /opt/ha-voice/src
./install.sh
```

The script is idempotent. It installs packages, creates the venv, downloads the
models, copies the units and enables the services. Allow five to ten minutes
depending on bandwidth, 640 MB of which is the model.

For one half only: `./install.sh --asr` or `./install.sh --tts`.

## Mandatory post-install verification

```sh
/opt/ha-voice/venv/bin/python /opt/ha-voice/src/scripts/selftest.py
```

This must print `OK: full chain operational`. It exercises both services over
the real Wyoming protocol, asks the TTS for a sentence, feeds that audio to the
STT and checks that text comes back. A failure here forbids declaring the
install successful, even if `systemctl` says `active`: a unit can run and serve
nothing.

## Engine choices, and how to adapt them

**Transcription.** `onnx-asr` with the OpenVINO plugin is the default and the
fastest on CPU. NeMo-Speech.cpp runs the same Parakeet model through a compiled
ggml binary; it does not speak Wyoming:

```sh
./scripts/build_nemo_asr.sh --list
./scripts/build_nemo_asr.sh --preset cpu-asr     # AVX2, CPU only
./scripts/build_nemo_asr.sh --preset vulkan-asr  # any Vulkan GPU
```

**Synthesis.** Pocket TTS is the default; it produces audio faster than real
time on a desktop CPU. Qwen3-TTS gives a more natural voice but costs a factor
of 3 on that same hardware:

```sh
./scripts/install_qwen_tts.sh
systemctl disable --now wyoming-pocket-tts   # frees port 10200
```

Both TTS engines listen on 10200: they are mutually exclusive.

## Verified traps, do not rediscover them

`wyoming-onnx-asr` is not on PyPI. It installs from its GitHub tag, which
`install.sh` already does. `pip install wyoming-onnx-asr` fails.

A moved venv stops working: its scripts carry absolute paths in their shebang.
Recreate it instead of moving it.

Inside an LXC container, ONNX Runtime fails to pin its threads and prints
`pthread_setaffinity_np failed ... mask: {3}`. The message has no effect on the
result, but set `ASR_THREADS=2`, never the vCPU count.

The standard Pocket TTS binary requires AVX2. On an older CPU, take the `-v2`
archive from the project releases and adjust `POCKET_ARCHIVE` in `install.sh`.
Without it the service dies on `Illegal instruction`.

`supports_synthesize_streaming` must stay `False`. At `True`, Home Assistant
serves a WAV of unknown size that the Android Companion app refuses to play,
while the web UI voice test keeps working. The symptom is misleading.

## What you must not do

Do not modify third-party source (onnx-asr, wyoming-onnx-asr, Pocket TTS,
qwentts.cpp). Every adaptation goes through environment variables, systemd
units or command-line options.

Do not add services or cron jobs. The chain fits in three units.

Do not assume an accelerator will be faster. On the reference iGPU, all three
backends tested lose to the CPU. Measure before changing anything;
`docs/benchmarks-igpu.md` documents the method.

## Expected report

After an install or a change, hand back raw facts: `selftest.py` output, unit
states, listening ports, and every measured value with the command that produced
it. A concluding sentence without those elements proves nothing.
