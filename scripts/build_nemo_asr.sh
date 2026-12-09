#!/usr/bin/env bash
# Build NeMo-Speech.cpp, an alternative transcription engine.
#
# What it is for: getting a standalone binary, no Python and no ONNX Runtime, to
# transcribe from the command line or serve an OpenAI-compatible API.
# This is NOT the Wyoming path used by default: Home Assistant goes through
# onnx-asr (see install.sh). NeMo-Speech.cpp does not speak Wyoming.
#
# On the reference hardware it is two and a half times slower than onnx-asr with
# OpenVINO: 1 521 ms against 614 ms on 10 s of audio. Reserve it for diagnostics,
# or for a CPU where ONNX Runtime cannot load the OpenVINO plugin.
#
# Usage:
#   sudo ./build_nemo_asr.sh                    # cpu-asr preset (AVX2)
#   sudo ./build_nemo_asr.sh --preset vulkan-asr
#   sudo ./build_nemo_asr.sh --preset both
#   sudo ./build_nemo_asr.sh --list             # available presets
set -euo pipefail

SRC=${NEMO_SRC:-/opt/ha-voice/NeMo-Speech.cpp}
PRESET=cpu-asr
JOBS=$(nproc)

while [ $# -gt 0 ]; do
  case "$1" in
    --preset) PRESET="$2"; shift 2 ;;
    --src) SRC="$2"; shift 2 ;;
    --list) LIST_ONLY=1; shift ;;
    -j) JOBS="$2"; shift 2 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

log() { printf '\n== %s\n' "$*"; }

if [ "${LIST_ONLY:-0}" = 1 ]; then
  echo "presets: cpu-asr, vulkan-asr (cuda-asr and metal-asr exist upstream)"
  echo "cpu-asr   : AVX2/AVX512 depending on the CPU, no GPU required"
  echo "vulkan-asr: any Vulkan GPU, Intel iGPU included"
  exit 0
fi

[ "$(id -u)" -eq 0 ] || { echo "must run as root" >&2; exit 1; }

log "build dependencies"
apt-get update -qq
apt-get install -y -qq --no-install-recommends \
  build-essential cmake ninja-build git \
  libsentencepiece-dev

if [ "$PRESET" = "vulkan-asr" ] || [ "$PRESET" = "both" ]; then
  apt-get install -y -qq --no-install-recommends libvulkan-dev vulkan-tools glslc
fi

if [ ! -d "$SRC/.git" ]; then
  log "fetching NeMo-Speech.cpp"
  git clone --depth 1 https://github.com/NVIDIA/NeMo-Speech.cpp "$SRC"
  git -C "$SRC" submodule update --init llama.cpp
fi

# The project script patches ggml/llama.cpp: never call cmake directly, or the
# submodules are left unprepared.
log "configuring ($PRESET)"
(cd "$SRC" && ./scripts/configure.sh "$PRESET")

log "building ($PRESET, $JOBS jobs)"
(cd "$SRC" && cmake --build --preset "$PRESET" -j "$JOBS")

BIN="$SRC/build/$PRESET/bin/nemo-speech"
if [ -x "$BIN" ]; then
  log "binary ready"
  "$BIN" --version || true
  echo "note: $BIN ships without weights. Fetch them with"
  echo "  $BIN model list"
  echo "  $BIN pull parakeet-tdt"
  echo "transcribe with"
  echo "  $BIN transcribe file.wav --model parakeet-tdt --device cpu"
else
  echo "build finished but $BIN is missing, check the output above" >&2
  exit 1
fi
