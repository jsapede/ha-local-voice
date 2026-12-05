#!/usr/bin/env bash
# Compilation de NeMo-Speech.cpp, moteur de transcription alternatif.
#
# À quoi ça sert : disposer d'un binaire autonome, sans Python ni ONNX Runtime,
# pour transcrire en ligne de commande ou servir une API compatible OpenAI.
# Ce n'est PAS le chemin Wyoming utilisé par défaut : Home Assistant passe par
# onnx-asr (voir install.sh). NeMo-Speech.cpp ne parle pas Wyoming.
#
# Sur le matériel de référence, il est deux fois et demie plus lent que
# onnx-asr + OpenVINO : 1 521 ms contre 614 ms sur 10 s d'audio. À réserver au
# diagnostic ou à un CPU où l'ONNX Runtime ne prend pas le plugin OpenVINO.
#
# Usage :
#   sudo ./build_nemo_asr.sh                    # preset cpu-asr (AVX2)
#   sudo ./build_nemo_asr.sh --preset vulkan-asr
#   sudo ./build_nemo_asr.sh --preset both
#   sudo ./build_nemo_asr.sh --list             # presets disponibles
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
    *) echo "option inconnue : $1" >&2; exit 2 ;;
  esac
done

log() { printf '\n== %s\n' "$*"; }

if [ "${LIST_ONLY:-0}" = 1 ]; then
  echo "presets : cpu-asr, vulkan-asr (cuda-asr et metal-asr existent en amont)"
  echo "cpu-asr   : AVX2/AVX512 selon le CPU, pas de GPU requis"
  echo "vulkan-asr: tout GPU Vulkan, y compris iGPU Intel"
  exit 0
fi

[ "$(id -u)" -eq 0 ] || { echo "à lancer en root" >&2; exit 1; }

log "dépendances de compilation"
apt-get update -qq
apt-get install -y -qq --no-install-recommends \
  build-essential cmake ninja-build git \
  libsentencepiece-dev

if [ "$PRESET" = "vulkan-asr" ] || [ "$PRESET" = "both" ]; then
  apt-get install -y -qq --no-install-recommends libvulkan-dev vulkan-tools glslc
fi

if [ ! -d "$SRC/.git" ]; then
  log "récupération de NeMo-Speech.cpp"
  git clone --depth 1 https://github.com/NVIDIA/NeMo-Speech.cpp "$SRC"
  git -C "$SRC" submodule update --init llama.cpp
fi

# Le script du projet applique des patches ggml/llama.cpp : ne jamais appeler
# cmake directement, sinon les sous-modules ne sont pas préparés.
log "configuration ($PRESET)"
(cd "$SRC" && ./scripts/configure.sh "$PRESET")

log "compilation ($PRESET, $JOBS tâches)"
(cd "$SRC" && cmake --build --preset "$PRESET" -j "$JOBS")

BIN="$SRC/build/$PRESET/bin/nemo-speech"
if [ -x "$BIN" ]; then
  log "binaire prêt"
  "$BIN" --version || true
  echo "modèle : $BIN est livré sans poids. Téléchargez-les avec"
  echo "  $BIN model list"
  echo "  $BIN pull parakeet-tdt"
  echo "transcription :"
  echo "  $BIN transcribe fichier.wav --model parakeet-tdt --device cpu"
else
  echo "compilation terminée mais $BIN est absent, vérifiez la sortie ci-dessus" >&2
  exit 1
fi
