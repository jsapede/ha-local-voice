#!/usr/bin/env python3
"""End-to-end self-test of the Wyoming chain.

1. TTS: ask the bridge for a sentence, check that a non-empty WAV comes back.
2. ASR: send that WAV to the transcription server, check that text comes out.

Both listen on loopback by default; pass the URIs as arguments if the services
run elsewhere.

Usage:
    /opt/ha-voice/venv/bin/python scripts/selftest.py
    /opt/ha-voice/venv/bin/python scripts/selftest.py tcp://host:10200 tcp://host:10300
"""

import asyncio
import io
import sys
import wave

from wyoming.asr import Transcribe, Transcript
from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.client import AsyncTcpClient
from wyoming.info import Describe, Info
from wyoming.tts import Synthesize

TTS_URI = sys.argv[1] if len(sys.argv) > 1 else "tcp://127.0.0.1:10200"
ASR_URI = sys.argv[2] if len(sys.argv) > 2 else "tcp://127.0.0.1:10300"
# French on purpose: it exercises the French voice and its pronunciation.
PHRASE = "Bonjour, ceci est un test de la chaine vocale locale."


async def describe(uri: str) -> None:
    async with AsyncTcpClient.from_uri(uri) as client:
        await client.write_event(Describe().event())
        while True:
            event = await client.read_event()
            if event is None:
                raise SystemExit(f"{uri}: no answer to Describe")
            if Info.is_type(event.type):
                info = Info.from_event(event)
                if info.tts:
                    program = info.tts[0]
                    voices = ", ".join(v.name for v in program.voices)
                    print(f"{uri}: TTS {program.name} | voice {voices} | streaming={program.supports_synthesize_streaming}")
                for program in info.asr:
                    languages = ",".join(program.models[0].languages[:5]) + "..."
                    print(f"{uri}: ASR {program.name} | languages {languages}")
                return


async def synthesize(text: str) -> bytes:
    pcm = io.BytesIO()
    rate = width = channels = None
    async with AsyncTcpClient.from_uri(TTS_URI) as client:
        await client.write_event(Synthesize(text=text).event())
        while True:
            event = await client.read_event()
            if event is None:
                break
            if AudioStart.is_type(event.type):
                start = AudioStart.from_event(event)
                rate, width, channels = start.rate, start.width, start.channels
            elif AudioChunk.is_type(event.type):
                pcm.write(AudioChunk.from_event(event).audio)
            elif AudioStop.is_type(event.type):
                break
    if not pcm.getvalue():
        raise SystemExit("TTS: no audio received")
    print(f"TTS: {len(pcm.getvalue()) / (rate * width * channels):.2f} s of audio at {rate} Hz")
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(width)
        wav.setframerate(rate)
        wav.writeframes(pcm.getvalue())
    return out.getvalue()


async def transcribe(wav_bytes: bytes) -> None:
    with wave.open(io.BytesIO(wav_bytes), "rb") as wav:
        rate = wav.getframerate()
        width = wav.getsampwidth()
        channels = wav.getnchannels()
        pcm = wav.readframes(wav.getnframes())

    async with AsyncTcpClient.from_uri(ASR_URI) as client:
        await client.write_event(Transcribe().event())
        await client.write_event(AudioStart(rate=rate, width=width, channels=channels).event())
        payload = 8192
        for offset in range(0, len(pcm), payload):
            await client.write_event(
                AudioChunk(rate=rate, width=width, channels=channels, audio=pcm[offset : offset + payload]).event()
            )
        await client.write_event(AudioStop().event())

        while True:
            event = await client.read_event()
            if event is None:
                raise SystemExit("ASR: no transcript")
            if Transcript.is_type(event.type):
                print(f'ASR: "{Transcript.from_event(event).text}"')
                return


async def main() -> None:
    await describe(TTS_URI)
    await describe(ASR_URI)
    await transcribe(await synthesize(PHRASE))
    print("OK: full chain operational")


asyncio.run(main())
