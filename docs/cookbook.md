# Cookbook

Short recipes for recurring tasks. Every command assumes the default install in
`/opt/ha-voice` and a root shell on the machine hosting the models.

## See what is running

```sh
systemctl status wyoming-asr pocket-tts wyoming-pocket-tts --no-pager
ss -lntp | grep -E ':10300|:10200|:8090'
journalctl -u wyoming-pocket-tts -n 30 --no-pager
```

## Change the voice

Pocket TTS publishes a single French voice, `estelle`. For another language, the
model and the voice change together:

```sh
# in systemd/pocket-tts.service, replace both options
--language german --default-voice juergen
```

Then align `POCKET_VOICE` in `systemd/wyoming-pocket-tts.service` on the new
name, and declare the language of the `TtsVoice` entry (`languages=["de"]`). An
unknown voice name makes the server fail at startup, not at the first request.

For French with a cloned voice, export the sample first:

```sh
/opt/ha-voice/pocket-tts/pocket-tts export-voice my-voice.wav my-voice.safetensors
```

then pass `--default-voice /opt/ha-voice/my-voice.safetensors`.

## Move a port

Three places must stay consistent: the server's listen option, the bridge
`WYOMING_URI`, and the Wyoming entry in Home Assistant.

```sh
systemctl edit wyoming-pocket-tts   # WYOMING_URI=tcp://0.0.0.0:10201
systemctl restart wyoming-pocket-tts
```

Add a new Wyoming entry in Home Assistant afterwards, then remove the old one. A
disabled entry pointing at a closed port fills the log every few minutes.

## Swap Pocket TTS for Qwen3-TTS

Only worth doing if your CPU holds the real-time factor. On the reference
hardware, Qwen produces 4.3 s of audio in 13 s.

```sh
sudo /opt/ha-voice/src/scripts/install_qwen_tts.sh
```

Both engines want port 10200 and use the same Wyoming service name. Disable the
old one first, otherwise systemd cannot bind the port:

```sh
systemctl disable --now wyoming-pocket-tts
```

In Home Assistant the entity changes name (`tts.qwen3_tts` instead of
`tts.pocket_tts`): attach it to the pipeline. Rolling back is the same two
commands in the other direction.

## Build NeMo-Speech.cpp

```sh
sudo /opt/ha-voice/src/scripts/build_nemo_asr.sh --list
sudo /opt/ha-voice/src/scripts/build_nemo_asr.sh --preset cpu-asr
sudo /opt/ha-voice/src/scripts/build_nemo_asr.sh --preset vulkan-asr
```

The binary lands in `build/<preset>/bin/`. It does not speak Wyoming: it is a
diagnostic tool or an OpenAI-compatible API, not the path Home Assistant uses.
Bridging it anyway means writing another bridge, and on a modest CPU you lose
the reason for trying.

## Wrap another engine in Wyoming

Wyoming is not HTTP and not JSON-RPC. It is a length-prefixed JSON event stream
over a TCP socket. One connection, one request at a time, the server replies on
the same socket. If your engine only speaks HTTP or a command line, a bridge is
the fifty lines below.

### The four things every bridge needs

1. **`describe`** must be answered first. Home Assistant sends it when the
   integration starts and builds its entities from the reply. Answer with an
   `info` event declaring the program name, the model and the languages. No
   `describe` reply, no integration.
2. **A fresh state per connection.** Do not keep audio buffers or partial text
   at module level; a retry on the same object corrupts the next request.
3. **An explicit terminal event.** For ASR it is `transcript`, for TTS
   `audio-stop`. Silence leaves Home Assistant waiting until its timeout.
4. **An error event, not an exception.** If the engine fails, send `error` with
   a message. Dropping the socket makes Home Assistant log a generic
   disconnect instead of the real cause.

### ASR direction

The client sends one `transcribe` event, then `audio-start` (rate, width,
channels), a series of `audio-chunk`, then `audio-stop`. You collect the PCM,
hand 16 kHz mono 16-bit to the engine, and reply with a single `transcript`
event containing the text and the language.

```python
from wyoming.asr import Transcribe, Transcript
from wyoming.audio import AudioChunk, AudioStart, AudioStop
from wyoming.info import AsrModel, AsrProgram, Attribution, Describe, Info
from wyoming.server import AsyncEventHandler, AsyncServer

# ponytail: one connection at a time, a lock per connection; the reference CPU
# already saturates with a single transcription, parallel workers would not help.
class Handler(AsyncEventHandler):
    async def handle_event(self, event):
        if Describe.is_type(event.type):
            await self.write_event(INFO.event())
            return True
        if Transcribe.is_type(event.type):
            self.pcm = bytearray()
            return True
        if AudioStart.is_type(event.type):
            start = AudioStart.from_event(event)
            self.rate, self.width, self.channels = start.rate, start.width, start.channels
            return True
        if AudioChunk.is_type(event.type):
            self.pcm += AudioChunk.from_event(event).audio
            return True
        if AudioStop.is_type(event.type):
            text = await asyncio.to_thread(run_engine, bytes(self.pcm))
            await self.write_event(Transcript(text=text).event())
            return True
        return True

await AsyncServer.from_uri("tcp://0.0.0.0:10300").run(lambda *a, **kw: Handler(INFO, *a, **kw))
```

`run_engine` is yours: a subprocess call to the compiled binary, an HTTP POST,
whatever the engine exposes. Keep it blocking and wrap it in `asyncio.to_thread`,
so the event loop stays free while the CPU works.

The `info` event must name the languages, or Home Assistant filters the model
out of the picker:

```python
INFO = Info(asr=[AsrProgram(
    name="my-engine", description="Parakeet via my-engine",
    attribution=Attribution(name="me", url="https://example.org"),
    installed=True, version="1.0",
    models=[AsrModel(name="parakeet-tdt-0.6b-v3", description="Parakeet",
                     attribution=Attribution(name="NVIDIA", url=""),
                     installed=True, languages=["fr", "en"], version="v3")],
)])
```

### TTS direction

The client sends one `synthesize` event carrying `text` and `voice`. You reply
with `audio-start` (rate, width, channels), as many `audio-chunk` as you like,
then `audio-stop`. PCM only: 16-bit mono, any rate, but declare the rate you
actually produce.

Two traps, both measured on this chain. Splitting the text into sentences only
helps if the engine is slower than real time; otherwise it damages prosody for
nothing. And `supports_synthesize_streaming` must be `False` in the `info`
event: at `True`, Home Assistant serves a WAV of unknown length that the
Android Companion app refuses to play.

### Test it without Home Assistant

`scripts/selftest.py` is a working Wyoming client for both directions. Point it
at your bridge:

```sh
/opt/ha-voice/venv/bin/python scripts/selftest.py tcp://127.0.0.1:10200 tcp://127.0.0.1:10300
```

It prints the `describe` content, then round-trips a sentence through TTS and
back through ASR. If your bridge answers that, Home Assistant will accept it.


## Change STT thread count

```sh
systemctl edit wyoming-asr   # Environment=ASR_THREADS=3
systemctl restart wyoming-asr
```

Never set the vCPU count. Inside an LXC container, ONNX Runtime reserves the
whole cpuset and throughput drops: measured 707 ms at 2 threads against 1 043 ms
at 4 on the same audio.

## Verify after any change

```sh
/opt/ha-voice/venv/bin/python /opt/ha-voice/src/scripts/selftest.py
```

The script fails if either service does not answer, if the TTS returns no audio,
or if no text comes back from transcription. Run it before calling a change
done.

## Start over

```sh
systemctl disable --now wyoming-asr pocket-tts wyoming-pocket-tts wyoming-qwen-tts qwen-tts
rm -rf /opt/ha-voice
rm -f /etc/systemd/system/{wyoming-asr,pocket-tts,wyoming-pocket-tts,qwen-tts,wyoming-qwen-tts}.service
systemctl daemon-reload
```

Then delete both Wyoming entries in Home Assistant. Every file lives under
`/opt/ha-voice`; nothing else is written on the system.

## Disk filling up

The transcription model weighs 640 MB, the venv 359 MB, Pocket TTS 24 MB plus
its downloaded model in `hf-cache`. If you tested Qwen, its weights take another
855 MB in `qwentts-models`. Delete that directory when unused:

```sh
du -sh /opt/ha-voice/*
rm -rf /opt/ha-voice/qwentts-models
```
