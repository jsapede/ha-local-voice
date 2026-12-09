#!/usr/bin/env python3
"""Wyoming bridge to Pocket TTS (Kyutai, 100M parameters, CPU).

Pocket TTS exposes a FastAPI server (`POST /tts`, multipart, WAV response at
24 kHz mono 16-bit PCM) but not the Wyoming protocol Home Assistant expects.
This bridge translates between the two.

No sentence splitting: Pocket synthesises faster than real time on this CPU, so
latency comes from the full generation, not from its scheduling. Splitting would
gain nothing and damage prosody.

`supports_synthesize_streaming` stays FALSE. With that flag at True, Home
Assistant serves a WAV whose header declares an unknown size, and the Android
Companion app refuses to play it: measured in logcat, `tts-start` is followed by
`run-end` three milliseconds later, with no `tts-end` and no playback.

Environment variables:
    POCKET_URL          Pocket server base      (default http://127.0.0.1:8090)
    POCKET_VOICE        voice advertised to Home Assistant (default estelle)
    POCKET_LANGUAGE     language code advertised to Home Assistant (default fr)
    POCKET_TIMEOUT      synthesis timeout, seconds (default 300)
    WYOMING_URI         Wyoming listen address  (default tcp://<WYOMING_HOST>:<WYOMING_PORT>)
    WYOMING_HOST        listen address          (default 0.0.0.0)
    WYOMING_PORT        listen port             (default 10200)
    CHUNK_BYTES         audio block size        (default 8192)
    WYOMING_LOG_LEVEL   logging level           (default INFO)
"""

import asyncio
import io
import logging
import os
import urllib.request
import uuid
import wave
from functools import partial

from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.error import Error
from wyoming.event import Event
from wyoming.info import Attribution, Describe, Info, TtsProgram, TtsVoice
from wyoming.server import AsyncEventHandler, AsyncServer
from wyoming.tts import Synthesize

POCKET_URL = os.environ.get("POCKET_URL", "http://127.0.0.1:8090").rstrip("/")
VOICE = os.environ.get("POCKET_VOICE", "estelle")
LANGUAGE = os.environ.get("POCKET_LANGUAGE", "fr")
URI = os.environ.get(
    "WYOMING_URI",
    "tcp://%s:%s"
    % (os.environ.get("WYOMING_HOST", "0.0.0.0"), os.environ.get("WYOMING_PORT", "10200")),
)
CHUNK_BYTES = int(os.environ.get("CHUNK_BYTES", "8192"))
TIMEOUT_S = int(os.environ.get("POCKET_TIMEOUT", "300"))
LOG_LEVEL = os.environ.get("WYOMING_LOG_LEVEL", "INFO").upper()

_LOGGER = logging.getLogger(__name__)


def wyoming_info() -> Info:
    return Info(
        tts=[
            TtsProgram(
                name="pocket-tts",
                description="Pocket TTS 100M, French, CPU",
                attribution=Attribution(
                    name="Kyutai", url="https://github.com/kyutai-labs/pocket-tts"
                ),
                installed=True,
                version="4.0.1",
                voices=[
                    TtsVoice(
                        name=VOICE,
                        description=f"Voice {VOICE}",
                        attribution=Attribution(
                            name="Kyutai", url="https://huggingface.co/kyutai/tts-voices"
                        ),
                        installed=True,
                        languages=[LANGUAGE],
                        version=None,
                    )
                ],
            )
        ]
    )


def _multipart(fields: dict[str, str]) -> tuple[bytes, str]:
    """Minimal multipart/form-data body, no external HTTP dependency."""
    boundary = uuid.uuid4().hex
    body = io.BytesIO()
    for name, value in fields.items():
        body.write(f"--{boundary}\r\n".encode())
        body.write(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode())
        body.write(value.encode("utf-8"))
        body.write(b"\r\n")
    body.write(f"--{boundary}--\r\n".encode())
    return body.getvalue(), f"multipart/form-data; boundary={boundary}"


def _synthesize_blocking(text: str) -> bytes:
    """Blocking HTTP call, run in a thread so the event loop stays free."""
    body, content_type = _multipart({"text": text})
    request = urllib.request.Request(
        f"{POCKET_URL}/tts",
        data=body,
        headers={"Content-Type": content_type},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_S) as response:
        return response.read()


class PocketTtsHandler(AsyncEventHandler):
    def __init__(self, info: Info, *args, **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self.info = info

    async def handle_event(self, event: Event) -> bool:
        if Describe.is_type(event.type):
            await self.write_event(self.info.event())
            return True

        if not Synthesize.is_type(event.type):
            return True

        text = Synthesize.from_event(event).text.strip()
        if not text:
            await self.write_event(AudioStop().event())
            return True

        try:
            wav_bytes = await asyncio.to_thread(_synthesize_blocking, text)
            with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
                rate = wav.getframerate()
                width = wav.getsampwidth()
                channels = wav.getnchannels()
                pcm = wav.readframes(wav.getnframes())
        except Exception as err:  # the Wyoming client still expects a reply
            _LOGGER.error("synthesis failed: %s", err)
            await self.write_event(Error(text=str(err)).event())
            return True

        await self.write_event(
            AudioStart(rate=rate, width=width, channels=channels).event()
        )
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

        seconds = len(pcm) / (rate * width * channels)
        _LOGGER.info("%d characters -> %.2f s of audio", len(text), seconds)
        return True


async def main() -> None:
    logging.basicConfig(
        level=LOG_LEVEL, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    server = AsyncServer.from_uri(URI)
    _LOGGER.info("Ready on %s -> %s (voice %s)", URI, POCKET_URL, VOICE)
    await server.run(partial(PocketTtsHandler, wyoming_info()))


if __name__ == "__main__":
    asyncio.run(main())
