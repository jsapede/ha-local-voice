# Containerised voice stack

Goal: rebuild the STT/TTS chain in three commands, without losing CPU
performance, and expose the same Wyoming ports to Home Assistant.

## 1. What the stack needs

Inventory taken from the reference installation, verified by reading the units
and the virtualenv.

Current chain: three processes, two published ports.

- `wyoming-asr` - listens on 0.0.0.0:10300. Python; 359 MB virtualenv.
- `pocket-tts` - listens on 127.0.0.1:8090. 24.6 MB Rust binary.
- `wyoming-pocket-tts` - listens on 0.0.0.0:10200, bridge to 8090.

Python dependencies of the ASR (versions pinned in `install.sh`):

    onnx-asr==0.10.1
    onnxruntime==1.32.0
    onnxruntime-ep-openvino==1.8.1
    wyoming==1.12.0
    git+https://github.com/tboby/wyoming-onnx-asr@v0.5.0

Dependency of the TTS bridge: `wyoming==1.12.0` only.

Heavy artefacts, mounted as volumes rather than baked into an image:

- Parakeet int8 model: 640 MB (`/models`)
- Pocket TTS weights: 217 MB (`/hf-cache`)

No PyTorch anywhere in the chain: the TTS is a prebuilt binary, the ASR runs on
ONNX Runtime. That is what keeps the images genuinely small.

## 2. Minimal base images

- ASR: `python:3.12-slim` plus `git` (for the package that is not on PyPI) and
  `libgomp1` (onnxruntime OpenMP). `onnxruntime-ep-openvino` already ships
  OpenVINO, so nothing has to be installed system-wide. Expected image size:
  700 to 900 MB.
- TTS: `debian:trixie-slim` plus `python3`, `python3-venv`, `curl`, `tar` for
  the Wyoming bridge. The Kyutai binary is static. Measured image: 258 MB (the
  400 to 500 MB estimate was too high: no PyTorch, prebuilt binary).
- ASR: measured image 809 MB, in line with the estimate.

Both images share the same build context - the repository root - so `scripts/`
is copied without duplicating it.

## 3. Files

    docker/asr/Dockerfile          # STT
    docker/tts/Dockerfile          # Pocket TTS engine + Wyoming bridge (same image)
    docker/compose.yaml            # 4 services: model init, asr, tts, bridge
    docker/.env.example            # every variable, with its default

## 3b. Configuration through environment variables

No variable is mandatory: without a `.env`, the stack starts with the measured
defaults. To override, copy `.env.example` to `docker/.env`.

Network: `BIND_ADDR` (0.0.0.0 by default, 127.0.0.1 to stay local),
`STT_PORT`, `TTS_PORT`. Internal ports stay at 10300 and 10200, so only the
published port moves and Home Assistant keeps the same path.

Speech recognition: `ASR_THREADS` (2 by default, do not use `nproc`),
`ASR_DEVICE` (CPU, GPU, GPU.0, AUTO), `ASR_LOG_LEVEL`.

Speech synthesis: `TTS_VOICE`, `TTS_LANGUAGE` (English word passed to the
engine, `french`), `TTS_LANGUAGE_CODE` (code advertised to Home Assistant,
`fr`), `TTS_MEM_LIMIT`, `TTS_TIMEOUT`.

Images and misc: `ASR_IMAGE`, `TTS_IMAGE`, `COMPOSE_PROJECT_NAME`,
`RESTART_POLICY`. The `tts` and `tts-bridge` services share the same image; only
the command differs.

On the script side: `wyoming_asr.py` accepts `ASR_HOST` and `ASR_PORT` (or
`ASR_URI` to force a full address, which wins when set); the bridge accepts
`WYOMING_HOST`, `WYOMING_PORT`, `POCKET_LANGUAGE`, `POCKET_TIMEOUT` and
`CHUNK_BYTES`.

`ASR_HOST`/`ASR_PORT` are pinned to `0.0.0.0:10300` in the compose file: those
are the internal ports, and only the publication (`BIND_ADDR`, `STT_PORT`)
moves. `ASR_URI` is not used by the images; the variable exists for non-Docker
installations.

Images are built locally and tagged `ha-local-voice-asr:local` and
`ha-local-voice-tts:local`. `ASR_IMAGE`/`TTS_IMAGE` let you point at another
registry or another tag.

## 4. Build and run

From the repository root:

    cd docker
    cp .env.example .env      # optional
    docker compose build
    docker compose up -d
    docker compose ps
    ss -lntp | grep -E ':10300|:10200'

Nothing changes on the Home Assistant side: Wyoming STT on `<ip>:10300`, TTS on
`<ip>:10200`. Port 8090 is not published.

End-to-end check, with the client already in the repository:

    python3 ../scripts/selftest.py tcp://127.0.0.1:10200 tcp://127.0.0.1:10300

It calls Describe on both services, asks the TTS for a sentence, then sends the
resulting WAV back to the STT and prints the transcription.

## Known constraints

- Docker inside an unprivileged LXC requires `features: nesting=1` and
  `keyctl=1` in the Proxmox config, plus a kernel that supports it.
- Disk: images plus volumes need about 2.5 GB. Check free space before
  building; a 25 GB container with 2 GB free is not enough.
- Storage driver: `overlay2` requires an ext4 or xfs backing filesystem. On a
  ZFS or Btrfs rootfs you need `fuse-overlayfs` (or `vfs`, which is very
  expensive in space). Check this on the target host before building.
- Threads: `ASR_THREADS=2` is pinned in the compose file. `cpus:` is
  deliberately absent: measured on the Docker host, a quota of 2.0 while ORT
  runs 2 threads saturating ~1.25 core each causes CFS throttling, median
  0.890 s against 0.491 s without a cap. Bound with `ASR_THREADS`, never with a
  CPU quota.
- The bridge starts before the engine has finished loading its model; it runs
  with `restart: unless-stopped` to absorb that delay. Behaviour not verified.

## Test result on a x86 mini PC

Hardware: i5-7200U (4 threads, AVX2), 15.8 GB RAM, Docker 29.10.1, Compose
5.8.1, overlayfs on btrfs, 88 GB free.

- Build of both images: success, no error. `asr:local` 809 MB, `tts:local`
  258 MB.
- `asr-models`: 4 files fetched in 8 s, `model ready`, exit 0. The `asr`
  service starts behind it thanks to
  `condition: service_completed_successfully`.
- Ports: 10200 and 10300 listening on 0.0.0.0 (v4 and v6), 8090 not published.
- Closed loop with `scripts/selftest.py`: the TTS produced 144,044 bytes of
  16-bit mono PCM at 24 kHz (3.00 s of audio); the STT returned
  "Bonjour, ceci est un test de la chaine Vocale Locale." for the sentence
  "Bonjour, ceci est la chaine vocale locale." - no word lost, two spurious
  capitals.
- Memory at rest: asr 1.11 GiB, tts 283 MiB, bridge 17.8 MiB.
- The volumes survive a `docker compose down`: `ha-local-voice_asr-models`
  (640 MB) and `ha-local-voice_hf-cache` (217 MB) stay on disk. To remove them:
  `docker volume rm ha-local-voice_asr-models ha-local-voice_hf-cache`.

Not measured: real per-request latency at this stage. Without a healthcheck,
`docker stats` shows 0 % at rest and says nothing about the load during
inference.

## Latency: container against systemd

Same chain, same reference WAV generated by the local TTS of each host, 5 to 10
timed STT calls, first cold call discarded.

Two machines are used below. They are labelled by role and CPU, nothing else.

- Host D (Docker), i5-7200U, 2 real cores, container capped at `cpus: "2.0"`:
  mean 0.848 s, median 0.890 s, min 0.538 s, max 1.302 s. During the call,
  `asr` stalls at 202 % then 163 % CPU - the cap bites.
- Host S (systemd), i5-9500T, 4 vCPU, no cap: mean 0.725 s, median 0.635 s,
  min 0.512 s, max 1.824 s. During the call, `wyoming-asr` takes 281.8 % CPU.

Reading: the best calls on both hosts are identical (0.538 s against 0.512 s).
The container therefore adds no latency of its own. The median gap comes from
two hardware causes, not from the port: a 2-core CPU instead of 4, and the
`cpus: 2.0` cap that prevents ORT from using its threads.

To settle it cleanly you would need the same CPU, or Host D re-run with
`cpus: "4.0"`: if the median joins the minimum, the container is cleared.

Test done, without touching the repository (override file):

- Host D with `cpus: "2.0"`: median 0.890 s, min 0.538 s
- Host D with `cpus: "4.0"`: median 0.491 s, min 0.479 s, i.e. **-45 %**
- Host S with systemd: median 0.635 s, min 0.512 s

The cap was the culprit: a CFS quota of 2.0 strangles two threads that each
saturate ~1.25 core. `cpus:` was removed from the compose file; `docker inspect`
confirmed 4,000,000,000 nanocpus before removal, and the distribution tightens
(spread 0.05 s against 0.77 s).

### Host S, same protocol

Host S runs **2 threads**, confirmed by four sources: the `Environment=` of the
unit, `/proc/<pid>/environ`, the startup line in the journal, and the CPU cost
per call (1.20 to 1.33 s of CPU for 0.54 to 0.68 s of wall time, i.e. 220-230 %,
where 3 threads would give ~300 %).

- Host S, load 9.19: median 0.635 s
- Host S, load ~7: median 0.575 s (min 0.535 s), first cold call 3.47 s

Gap against Host D without a cap: +0.084 s of median, i.e. +17 %. The gap
narrows when the host load drops, so host load weighs more than the thread
count. Any measurement on a container should record the load: lxcfs reports it
identically on the container and host side.

### 2, 3 and 4 threads, same audio on both hosts

Single 4.04 s file (193,964 bytes, md5 `4d0340866231bec48e58e014b5647d86`),
generated once by the TTS and then copied to the second host. One warm-up call
not counted, 10 timed calls per configuration. On Host D the `cpus:` quota is
forced to 4.0 and `NanoCpus` re-read at 4,000,000,000.

| Host | 2 threads | 3 threads | 4 threads |
|---|---|---|---|
| Host D, i5-7200U, 2 cores | **0.481 s** | 0.668 s | 0.700 s |
| Host S, i5-9500T, 4 vCPU | **0.513 s** | 0.666 s | 0.837 s |

CPU consumed per call (delta from `/proc`, not `top`), which explains the
ordering:

| Host | 2 threads | 3 threads | 4 threads |
|---|---|---|---|
| Host D | 243 % | 327 % | 380 % |
| Host S | 1.23 s | 1.99 s | 2.86 s |

Verdict: **2 threads on both machines**. More threads add total work without
reducing the time, and lengthen the distribution tail (up to 2.9 s at 4 threads
on Host S). The transcription is identical in all six configurations.

Measurement caveat: Host S ran under load 6 to 9 on 4 vCPU for the whole series,
which explains its variance; the ordering stays clear on medians as well as on
means.
