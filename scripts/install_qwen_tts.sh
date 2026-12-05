#!/usr/bin/env bash
# Install Qwen3-TTS 0.6B and its Wyoming bridge.
#
# WARNING: on a modest desktop CPU this engine is not usable for dialogue.
# Measured on an i5-9500T: a factor of 3 between audio duration and compute time,
# meaning 13 seconds of work for 4.3 seconds of speech. The voice catalogue and
# the French rendering are good; the speed is not. Prefer Pocket TTS
# (install.sh) unless you have a recent CPU or a GPU.
#
# What it installs: qwentts.cpp compiled, two GGUF models, two systemd units
# (engine on 8082, Wyoming bridge on 10200).
set -euo pipefail

ROOT=/opt/ha-voice
SRC="$ROOT/qwentts.cpp"
MODELS="$ROOT/qwentts-models"
COMMIT=2edb35f87b709a070b2d5379f77e5c52a1daa585
VOICE=${QWEN_VOICE:-vivian}

log() { printf '\n== %s\n' "$*"; }

[ "$(id -u)" -eq 0 ] || { echo "must run as root" >&2; exit 1; }

log "dependencies"
apt-get update -qq
apt-get install -y -qq --no-install-recommends build-essential cmake git curl ca-certificates

if [ ! -d "$SRC/.git" ]; then
  log "fetching qwentts.cpp"
  git clone https://github.com/ServeurpersoCom/qwentts.cpp "$SRC"
fi
git -C "$SRC" checkout "$COMMIT"

log "building"
cmake -S "$SRC" -B "$SRC/build" -DCMAKE_BUILD_TYPE=Release
cmake --build "$SRC/build" --target qwen-tts tts-server -j"$(nproc)"

log "models (about 855 MB)"
install -d "$MODELS"
# The "base" variant exposes no speakers: the timbre changes on every call and
# the voice name is rejected. "custom_voice" provides nine fixed voices.
[ -f "$MODELS/qwen-talker-0.6b-customvoice-Q4_K_M.gguf" ] || \
  curl -fL -o "$MODELS/qwen-talker-0.6b-customvoice-Q4_K_M.gguf" \
    "https://huggingface.co/Serveurperso/qwen3-tts-GGUF/resolve/main/qwen-talker-0.6b-customvoice-Q4_K_M.gguf"
[ -f "$MODELS/qwen-tokenizer-12hz-Q8_0.gguf" ] || \
  curl -fL -o "$MODELS/qwen-tokenizer-12hz-Q8_0.gguf" \
    "https://huggingface.co/Serveurperso/qwen3-tts-GGUF/resolve/main/qwen-tokenizer-12hz-Q8_0.gguf"

log "services"
install -m 0755 "$(dirname "$0")/wyoming_qwen_tts.py" "$ROOT/scripts/wyoming_qwen_tts.py"
install -m 0644 "$(dirname "$0")/../systemd/qwen-tts.service" /etc/systemd/system/
install -m 0644 "$(dirname "$0")/../systemd/wyoming-qwen-tts.service" /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now qwen-tts.service
systemctl enable --now wyoming-qwen-tts.service
sleep 5
systemctl is-active qwen-tts.service wyoming-qwen-tts.service

cat <<EOF

Installation complete. Voice served: $VOICE.
On the Home Assistant side, add a Wyoming integration on port 10200.

Measurement reminder on i5-9500T: first sound at 6 s, 13 to 26 s for a full
answer. Details in docs/measurements.md.
EOF
