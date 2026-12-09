# TTS - Pocket TTS 100M (Kyutai binary) + Wyoming bridge
# Build context: the repository root (dockerfile: docker/tts/Dockerfile)
FROM debian:trixie-slim

ARG POCKET_VERSION=3.3.0
ARG POCKET_RELEASE=v4.0.1

ENV PYTHONUNBUFFERED=1 \
    HF_HOME=/hf-cache

RUN apt-get update \
 && apt-get install -y --no-install-recommends \
      ca-certificates curl tar python3 python3-venv \
 && rm -rf /var/lib/apt/lists/*

# Prebuilt binary: no PyTorch, the image stays small.
RUN curl -fsSL -o /tmp/pocket.tar.gz \
      "https://github.com/kyutai-labs/pocket-tts/releases/download/${POCKET_RELEASE}/pocket-tts-${POCKET_VERSION}-x86_64-unknown-linux-gnu.tar.gz" \
 && tar xzf /tmp/pocket.tar.gz -C /opt \
 && mv "/opt/pocket-tts-${POCKET_VERSION}-x86_64-unknown-linux-gnu" /opt/pocket-tts \
 && rm /tmp/pocket.tar.gz \
 && /opt/pocket-tts/pocket-tts --version

# The Wyoming bridge is a Python client of the wyoming library.
RUN python3 -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir "wyoming==1.12.0"

COPY scripts/wyoming_pocket_tts.py /opt/ha-voice/scripts/wyoming_pocket_tts.py
WORKDIR /opt/ha-voice

EXPOSE 8090 10200

# The engine service; the bridge overrides `command` in compose.
CMD ["/opt/pocket-tts/pocket-tts", "serve", \
     "--language", "french", "--default-voice", "estelle", "--quantize", \
     "--host", "0.0.0.0", "--port", "8090"]
