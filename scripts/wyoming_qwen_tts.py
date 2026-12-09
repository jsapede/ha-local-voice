#!/usr/bin/env python3
"""Wyoming bridge to Qwen3-TTS (slow option, see docs/measurements.md).

Home Assistant speaks Wyoming; qwentts.cpp `tts-server` exposes an
OpenAI-compatible HTTP API. This bridge translates between the two.

Text is split into sentences and each one is sent as soon as it is ready. Qwen
generates every sentence in isolation and adds its own leading and trailing
silence, up to 1.2 seconds measured: we trim that silence, then insert a fixed
breath, otherwise the delivery becomes uneven.

On a small CPU expect a factor of 3 between audio duration and compute time.
This engine is offered for a machine with real resources; on the reference
hardware it makes the dialogue unusable.

`supports_synthesize_streaming` stays FALSE: with the flag at True, Home
Assistant serves a WAV whose header declares an unknown size, and the Android
Companion app refuses to play it.

Environment variables:
    QWEN_TTS_URL   tts-server endpoint    (default http://127.0.0.1:8082/v1/audio/speech)
    QWEN_VOICE     voice                  (default vivian)
    QWEN_BREATH_MS silence between sentences (default 200)
    WYOMING_URI    Wyoming listen address (default tcp://0.0.0.0:10200)
"""

import asyncio
import io
import json
import logging
import os
import re
import urllib.request
import wave
from array import array
from functools import partial

from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.event import Event
from wyoming.info import Attribution, Describe, Info, TtsProgram, TtsVoice
from wyoming.server import AsyncEventHandler, AsyncServer
from wyoming.tts import Synthesize

TTS_URL = os.environ.get("QWEN_TTS_URL", "http://127.0.0.1:8082/v1/audio/speech")
VOICE = os.environ.get("QWEN_VOICE", "vivian")
URI = os.environ.get("WYOMING_URI", "tcp://0.0.0.0:10200")
BREATH_MS = int(os.environ.get("QWEN_BREATH_MS", "200"))
CHUNK_BYTES = 8192
SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])\s+")

ATTRIBUTION = Attribution(
    name="Qwen",
    url="https://huggingface.co/Qwen/Qwen3-TTS-12Hz-0.6B-CustomVoice",
)

INFO = Info(
    tts=[
        TtsProgram(
            name="qwen3-tts",
            description="Qwen3-TTS 0.6B custom_voice, CPU",
            attribution=ATTRIBUTION,
            installed=True,
            version="1.2",
            voices=[
                TtsVoice(
                    name=VOICE,
                    description="Qwen3-TTS French voice",
                    attribution=ATTRIBUTION,
                    installed=True,
                    languages=["fr"],
                    version="1.0",
                )
            ],
        )
    ]
)


def synthesize(text: str, voice: str) -> bytes:
    payload = json.dumps(
        {"model": "qwen", "input": text, "voice": voice, "response_format": "wav"}
    ).encode()
    request = urllib.request.Request(
        TTS_URL, data=payload, headers={"Content-Type": "application/json"}
    )
    with urllib.request.urlopen(request, timeout=600) as response:
        return response.read()


def split_sentences(text: str) -> list[str]:
    return [part for part in (s.strip() for s in SENTENCE_SPLIT.split(text.strip())) if part]


def trim_silence(pcm: bytes, width: int, margin_ms: int = 80) -> bytes:
    """Remove leading and trailing silence while keeping a margin."""
    if width != 2:
        return pcm
    samples = array("h", pcm)
    peak = max((abs(s) for s in samples), default=0)
    if peak == 0:
        return pcm
    threshold = max(peak // 20, 200)  # about -26 dB below peak, floor against hiss
    start = next((i for i in range(len(samples)) if abs(samples[i]) >= threshold), 0)
    end = next(
        (i for i in range(len(samples) - 1, -1, -1) if abs(samples[i]) >= threshold),
        len(samples) - 1,
    )
    margin = int(24000 * margin_ms / 1000)
    return samples[max(0, start - margin) : min(len(samples), end + margin + 1)].tobytes()


def silence(ms: int, rate: int, width: int, channels: int) -> bytes:
    return b"\x00" * int(rate * width * channels * ms / 1000)


class QwenTtsHandler(AsyncEventHandler):
    def __init__(self, info: Info, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.info = info

    async def handle_event(self, event: Event) -> bool:
        if Describe.is_type(event.type):
            await self.write_event(self.info.event())
            return True
        if Synthesize.is_type(event.type):
            await self._speak(Synthesize.from_event(event))
            return True
        return True

    async def _speak(self, request: Synthesize) -> None:
        voice = VOICE
        if request.voice and request.voice.name:
            voice = request.voice.name

        started = False
        for index, sentence in enumerate(split_sentences(request.text)):
            try:
                wav_bytes = await asyncio.to_thread(synthesize, sentence, voice)
            except Exception as err:  # the Wyoming client expects a reply
                logging.error("synthesis failed (segment %d): %s", index + 1, err)
                break

            with wave.open(io.BytesIO(wav_bytes)) as wav:
                rate = wav.getframerate()
                width = wav.getsampwidth()
                channels = wav.getnchannels()
                pcm = trim_silence(wav.readframes(wav.getnframes()), width)

            if not started:
                await self.write_event(
                    AudioStart(rate=rate, width=width, channels=channels).event()
                )
                started = True
            else:
                pcm = silence(BREATH_MS, rate, width, channels) + pcm

            for offset in range(0, len(pcm), CHUNK_BYTES):
                await self.write_event(
                    AudioChunk(
                        rate=rate,
                        width=width,
                        channels=channels,
                        audio=pcm[offset : offset + CHUNK_BYTES],
                    ).event()
                )

        await self.write_event(AudioStop().event())


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    server = AsyncServer.from_uri(URI)
    logging.info("Ready on %s -> %s (voice %s)", URI, TTS_URL, VOICE)
    await server.run(partial(QwenTtsHandler, INFO))


if __name__ == "__main__":
    asyncio.run(main())
