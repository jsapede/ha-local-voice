---
name: ha-local-voice
description: Install or adapt a local voice chain (Parakeet STT, Pocket or Qwen TTS) served to Home Assistant over Wyoming.
---

# Local voice chain for Home Assistant

## When to use it

Someone wants speech-to-text or text-to-speech running on their own machine,
without cloud or GPU, wired into Home Assistant. The repository
`jsapede/ha-local-voice` contains the full install.

## What you must understand first

Home Assistant does not consume an OpenAI audio API. It speaks Wyoming, an
event protocol over TCP. A transcription endpoint exposed as
`POST /v1/audio/transcriptions` does not plug in as-is: you need a Wyoming
server, or a bridge that imitates one.

Only two engines hold real time on a desktop CPU without a GPU: Parakeet TDT
0.6B for transcription, Pocket TTS for synthesis. Qwen3-TTS renders a more
natural voice and costs a factor of 3 on that same hardware.

## Install

```sh
git clone https://github.com/jsapede/ha-local-voice.git
cd ha-local-voice
sudo ./install.sh
/opt/ha-voice/venv/bin/python /opt/ha-voice/src/scripts/selftest.py
```

`install.sh` is idempotent and accepts `--asr` or `--tts`. Everything installs
under `/opt/ha-voice`.

## Verify, never assume

`systemctl is-active` does not prove a service answers. The control that counts
is `scripts/selftest.py`: it queries both services over Wyoming, asks the TTS
for a sentence, feeds the audio to the STT and checks that text comes back.

In Home Assistant, `conversation.process` with `return_response` returns the
exact text that will go to the TTS, without playing sound. That is how you
measure a voice agent's answer length.

## Decisions and traps

Set STT threads to 2, never to the vCPU count: inside an LXC container, ONNX
Runtime reserves the whole cpuset and gets slower.

`supports_synthesize_streaming` stays `False`. At `True`, the Android Companion
app receives a WAV of unknown length and plays nothing, while the web UI voice
test still works.

`wyoming-onnx-asr` does not exist on PyPI; install it from its GitHub tag.

On the reference hardware, Vulkan and OpenVINO GPU are slower than the CPU, iGPU
included. Those measurements do not transfer to other hardware: measure before
concluding.

## Adapting the build

`scripts/build_nemo_asr.sh --preset cpu-asr` produces a standalone binary
(AVX2 depending on the CPU), `--preset vulkan-asr` a GPU build. That binary does
not speak Wyoming: it serves diagnostics or an OpenAI-compatible API.

`scripts/install_qwen_tts.sh` installs Qwen3-TTS and its Wyoming bridge,
provided the CPU holds the real-time factor.

## Repository references

`README.md` for the overview, `docs/home-assistant.md` for the wiring,
`docs/cookbook.md` for recipes, `docs/benchmarks-igpu.md` for hardware numbers,
`docs/agent-install.md` for unattended installation by an agent.
