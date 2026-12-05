#!/usr/bin/env bash
# Full installation of the local voice chain for Home Assistant:
#   - STT  Parakeet TDT 0.6B v3 (int8, OpenVINO CPU)  -> Wyoming 10300
#   - TTS  Pocket TTS 100M (French, voice estelle)     -> Wyoming 10200
#
# Tested on Debian 13 (trixie) and Ubuntu 24.04, x86_64 with AVX2, without GPU.
# Everything installs under /opt/ha-voice. Idempotent: rerunning updates.
#
# Usage:
#   sudo ./install.sh            # STT + TTS
#   sudo ./install.sh --asr      # STT only
#   sudo ./install.sh --tts      # TTS only
set -euo pipefail

ROOT=/opt/ha-voice
VENV="$ROOT/venv"
MODELS="$ROOT/models"
POCKET_DIR="$ROOT/pocket-tts"
POCKET_VERSION=3.3.0
POCKET_RELEASE=v4.0.1
POCKET_ARCHIVE="pocket-tts-${POCKET_VERSION}-x86_64-unknown-linux-gnu.tar.gz"
POCKET_URL="https://github.com/kyutai-labs/pocket-tts/releases/download/${POCKET_RELEASE}/${POCKET_ARCHIVE}"

WITH_ASR=1
WITH_TTS=1
for arg in "$@"; do
  case "$arg" in
    --asr) WITH_TTS=0 ;;
    --tts) WITH_ASR=0 ;;
    *) echo "unknown option: $arg" >&2; exit 2 ;;
  esac
done

log() { printf '\n== %s\n' "$*"; }

[ "$(id -u)" -eq 0 ] || { echo "must run as root" >&2; exit 1; }

if ! grep -qm1 avx2 /proc/cpuinfo; then
  cat >&2 <<'EOF'
This CPU does not expose AVX2: the standard Pocket TTS binary will not start.
Take the "-v2" (SSE4.2) archive from the releases page and adjust
POCKET_ARCHIVE in this script.
EOF
  exit 1
fi

log "system dependencies"
apt-get update -qq
apt-get install -y -qq --no-install-recommends \
  python3 python3-venv python3-pip curl ca-certificates tar

log "directory layout $ROOT"
install -d "$ROOT" "$MODELS" "$ROOT/scripts"

if [ "$WITH_ASR" -eq 1 ]; then
  log "STT - Python environment"
  [ -d "$VENV" ] || python3 -m venv "$VENV"
  "$VENV/bin/pip" install --quiet --upgrade pip

  # Versions measured in production. onnxruntime-ep-openvino provides the
  # OpenVINO plugin; without it model loading fails with ModuleNotFoundError.
  # `wyoming-onnx-asr` is not published on PyPI: install it from its tag.
  "$VENV/bin/pip" install --quiet \
    "onnx-asr==0.10.1" \
    "onnxruntime==1.32.0" \
    "onnxruntime-ep-openvino==1.8.1" \
    "wyoming==1.12.0" \
    "git+https://github.com/tboby/wyoming-onnx-asr@v0.5.0"

  log "STT - Parakeet model (640 MB on first run)"
  ASR_MODEL_DIR="$MODELS" "$VENV/bin/python" - <<'PY'
import os

import onnx_asr

name = "nemo-parakeet-tdt-0.6b-v3"
path = os.path.join(os.environ["ASR_MODEL_DIR"], name)
onnx_asr.load_model(name, path=path, quantization="int8")
print(f"model ready: {path}")
PY

  install -m 0755 "$(dirname "$0")/scripts/wyoming_asr.py" "$ROOT/scripts/wyoming_asr.py"
  install -m 0644 "$(dirname "$0")/systemd/wyoming-asr.service" /etc/systemd/system/
fi

if [ "$WITH_TTS" -eq 1 ]; then
  log "TTS - Pocket TTS $POCKET_VERSION binary"
  if [ ! -x "$POCKET_DIR/pocket-tts" ]; then
    curl -fsSL -o "$ROOT/$POCKET_ARCHIVE" "$POCKET_URL"
    tar xzf "$ROOT/$POCKET_ARCHIVE" -C "$ROOT"
    rm -f "$ROOT/$POCKET_ARCHIVE"
    mv "$ROOT/pocket-tts-${POCKET_VERSION}-x86_64-unknown-linux-gnu" "$POCKET_DIR"
  fi
  "$POCKET_DIR/pocket-tts" --version

  install -m 0755 "$(dirname "$0")/scripts/wyoming_pocket_tts.py" "$ROOT/scripts/wyoming_pocket_tts.py"
  install -m 0644 "$(dirname "$0")/systemd/pocket-tts.service" /etc/systemd/system/
  install -m 0644 "$(dirname "$0")/systemd/wyoming-pocket-tts.service" /etc/systemd/system/
fi

log "services"
systemctl daemon-reload
if [ "$WITH_ASR" -eq 1 ]; then systemctl enable --now wyoming-asr.service; fi
if [ "$WITH_TTS" -eq 1 ]; then
  # The server must finish loading its model before the bridge starts.
  systemctl enable --now pocket-tts.service
  systemctl enable --now wyoming-pocket-tts.service
fi

log "state"
for unit in wyoming-asr pocket-tts wyoming-pocket-tts; do
  systemctl is-enabled "$unit" >/dev/null 2>&1 || continue
  printf '%-22s %s\n' "$unit" "$(systemctl is-active "$unit")"
done
ss -lntp 2>/dev/null | grep -E ':10300|:10200|:8090' || true

cat <<'EOF'

Installation complete. On the Home Assistant side:
  Settings > Devices and services > Add integration > Wyoming
    STT: host = this machine's IP, port = 10300
    TTS: host = this machine's IP, port = 10200

Then attach both entities to the voice assistant pipeline.
Full walkthrough, including conversation agent tuning:
  docs/home-assistant.md
EOF
