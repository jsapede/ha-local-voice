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
