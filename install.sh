#!/usr/bin/env bash
# Installation complète de la chaîne vocale locale pour Home Assistant :
#   - STT  Parakeet TDT 0.6B v3 (int8, OpenVINO CPU)  -> Wyoming 10300
#   - TTS  Pocket TTS 100M (français, voix estelle)    -> Wyoming 10200
#
# Testé sur Debian 13 (trixie) et Ubuntu 24.04, x86_64 avec AVX2, sans GPU.
# Tout s'installe sous /opt/ha-voice. Idempotent : relancer met à jour.
#
# Usage :
#   sudo ./install.sh            # STT + TTS
#   sudo ./install.sh --asr      # STT seulement
#   sudo ./install.sh --tts      # TTS seulement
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
    *) echo "option inconnue : $arg" >&2; exit 2 ;;
  esac
done

log() { printf '\n== %s\n' "$*"; }

[ "$(id -u)" -eq 0 ] || { echo "à lancer en root" >&2; exit 1; }

if ! grep -qm1 avx2 /proc/cpuinfo; then
  cat >&2 <<'EOF'
Ce CPU n'expose pas AVX2 : le binaire Pocket TTS standard ne démarrera pas.
Prenez l'archive « -v2 » (SSE4.2) sur la page des releases et adaptez
POCKET_ARCHIVE dans ce script.
EOF
  exit 1
fi

log "dépendances système"
apt-get update -qq
apt-get install -y -qq --no-install-recommends \
  python3 python3-venv python3-pip curl ca-certificates tar

log "arborescence $ROOT"
install -d "$ROOT" "$MODELS" "$ROOT/scripts"

if [ "$WITH_ASR" -eq 1 ]; then
  log "STT — environnement Python"
  [ -d "$VENV" ] || python3 -m venv "$VENV"
  "$VENV/bin/pip" install --quiet --upgrade pip

  # Versions mesurées en production. onnxruntime-ep-openvino fournit le plugin
  # OpenVINO ; sans lui, le chargement du modèle échoue en ModuleNotFoundError.
  # `wyoming-onnx-asr` n'est pas publié sur PyPI : on l'installe depuis son tag.
  "$VENV/bin/pip" install --quiet \
    "onnx-asr==0.10.1" \
    "onnxruntime==1.32.0" \
    "onnxruntime-ep-openvino==1.8.1" \
    "wyoming==1.12.0" \
    "git+https://github.com/tboby/wyoming-onnx-asr@v0.5.0"

  log "STT — modèle Parakeet (640 Mo au premier lancement)"
  ASR_MODEL_DIR="$MODELS" "$VENV/bin/python" - <<'PY'
import os

import onnx_asr

name = "nemo-parakeet-tdt-0.6b-v3"
path = os.path.join(os.environ["ASR_MODEL_DIR"], name)
onnx_asr.load_model(name, path=path, quantization="int8")
print(f"modèle prêt : {path}")
PY

  install -m 0755 "$(dirname "$0")/scripts/wyoming_asr.py" "$ROOT/scripts/wyoming_asr.py"
  install -m 0644 "$(dirname "$0")/systemd/wyoming-asr.service" /etc/systemd/system/
fi

if [ "$WITH_TTS" -eq 1 ]; then
  log "TTS — binaire Pocket TTS $POCKET_VERSION"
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
  # Le serveur doit avoir fini de charger le modèle avant le pont.
  systemctl enable --now pocket-tts.service
  systemctl enable --now wyoming-pocket-tts.service
fi

log "état"
for unit in wyoming-asr pocket-tts wyoming-pocket-tts; do
  systemctl is-enabled "$unit" >/dev/null 2>&1 || continue
  printf '%-22s %s\n' "$unit" "$(systemctl is-active "$unit")"
done
ss -lntp 2>/dev/null | grep -E ':10300|:10200|:8090' || true

cat <<'EOF'

Installation terminée. Côté Home Assistant :
  Paramètres > Appareils et services > Ajouter une intégration > Wyoming
    STT : hôte = IP de cette machine, port = 10300
    TTS : hôte = IP de cette machine, port = 10200

Puis rattachez les deux entités au pipeline de l'assistant vocal.
Détail complet, y compris le réglage de l'agent de conversation :
  docs/home-assistant.md
EOF
