#!/usr/bin/env bash
# Installation de Qwen3-TTS 0.6B et de son pont Wyoming.
#
# AVERTISSEMENT : sur un CPU de bureau modeste, ce moteur n'est pas utilisable
# en dialogue. Mesuré sur un i5-9500T : facteur 3 entre la durée d'audio et le
# temps de calcul, soit 13 s de calcul pour 4,3 s de parole. Le catalogue de
# voix et le rendu français sont bons, la vitesse ne l'est pas. Préférez Pocket
# TTS (install.sh) sauf si vous disposez d'un CPU récent ou d'un GPU.
#
# Ce que ça installe : qwentts.cpp compilé, deux modèles GGUF, deux services
# systemd (moteur sur 8082, pont Wyoming sur 10200).
set -euo pipefail

ROOT=/opt/ha-voice
SRC="$ROOT/qwentts.cpp"
MODELS="$ROOT/qwentts-models"
COMMIT=2edb35f87b709a070b2d5379f77e5c52a1daa585
VOICE=${QWEN_VOICE:-vivian}

log() { printf '\n== %s\n' "$*"; }

[ "$(id -u)" -eq 0 ] || { echo "à lancer en root" >&2; exit 1; }

log "dépendances"
apt-get update -qq
apt-get install -y -qq --no-install-recommends build-essential cmake git curl ca-certificates

if [ ! -d "$SRC/.git" ]; then
  log "récupération de qwentts.cpp"
  git clone https://github.com/ServeurpersoCom/qwentts.cpp "$SRC"
fi
git -C "$SRC" checkout "$COMMIT"

log "compilation"
cmake -S "$SRC" -B "$SRC/build" -DCMAKE_BUILD_TYPE=Release
cmake --build "$SRC/build" --target qwen-tts tts-server -j"$(nproc)"

log "modèles (environ 855 Mo)"
install -d "$MODELS"
# La variante « base » n'expose aucun locuteur : le timbre change à chaque
# appel et le nom de voix est rejeté. « custom_voice » fournit neuf voix fixes.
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

Installation terminée. Voix servie : $VOICE.
Côté Home Assistant, ajoutez une intégration Wyoming sur le port 10200.

Rappel des mesures sur i5-9500T : premier son à 6 s, 13 à 26 s pour une
réponse complète. Le détail est dans docs/measurements.md.
EOF
