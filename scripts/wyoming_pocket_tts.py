#!/usr/bin/env python3
"""Pont Wyoming vers Pocket TTS (Kyutai, 100M paramètres, CPU).

Pocket TTS expose un serveur FastAPI (`POST /tts`, multipart, réponse WAV
24 kHz mono PCM 16 bits) mais pas le protocole Wyoming que Home Assistant
attend. Ce pont traduit les deux.

Pas de découpage par phrase : Pocket synthétise plus vite que le temps réel
sur ce CPU, donc la latence vient de la génération complète, pas de son
ordonnancement. Découper n'apporterait rien et abîmerait la prosodie.

`supports_synthesize_streaming` reste FAUX. Avec ce drapeau à True, Home
Assistant sert un WAV dont l'en-tête annonce une taille inconnue, et
l'application Android Companion refuse de le lire : mesuré au logcat, on
obtient `tts-start` suivi de `run-end` trois millisecondes plus tard, sans
`tts-end` ni lecture.

Variables d'environnement :
    POCKET_URL    base du serveur Pocket  (défaut http://127.0.0.1:8090)
    POCKET_VOICE  voix annoncée à Home Assistant (défaut estelle)
    WYOMING_URI   écoute Wyoming          (défaut tcp://0.0.0.0:10200)
    CHUNK_BYTES   taille des blocs audio  (défaut 8192)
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
URI = os.environ.get("WYOMING_URI", "tcp://0.0.0.0:10200")
CHUNK_BYTES = int(os.environ.get("CHUNK_BYTES", "8192"))
TIMEOUT_S = int(os.environ.get("POCKET_TIMEOUT", "300"))

_LOGGER = logging.getLogger(__name__)


def wyoming_info() -> Info:
    return Info(
        tts=[
            TtsProgram(
                name="pocket-tts",
                description="Pocket TTS 100M, français, CPU",
                attribution=Attribution(
                    name="Kyutai", url="https://github.com/kyutai-labs/pocket-tts"
                ),
                installed=True,
                version="4.0.1",
                voices=[
                    TtsVoice(
                        name=VOICE,
                        description=f"Voix française {VOICE}",
                        attribution=Attribution(
                            name="Kyutai", url="https://huggingface.co/kyutai/tts-voices"
                        ),
                        installed=True,
                        languages=["fr"],
                        version=None,
                    )
                ],
            )
        ]
    )


def _multipart(fields: dict[str, str]) -> tuple[bytes, str]:
    """Corps multipart/form-data minimal, sans dépendance HTTP externe."""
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
    """Appel HTTP bloquant. Exécuté dans un thread pour ne pas geler la boucle."""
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
        except Exception as err:  # le client Wyoming attend une réponse
            _LOGGER.error("échec de synthèse : %s", err)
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
        _LOGGER.info("%d caractères → %.2f s d'audio", len(text), seconds)
        return True


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    server = AsyncServer.from_uri(URI)
    _LOGGER.info("Ready on %s → %s (voix %s)", URI, POCKET_URL, VOICE)
    await server.run(partial(PocketTtsHandler, wyoming_info()))


if __name__ == "__main__":
    asyncio.run(main())
