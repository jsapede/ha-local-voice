---
name: ha-local-voice
description: Installer ou adapter une chaîne vocale locale (STT Parakeet, TTS Pocket ou Qwen) branchée sur Home Assistant en Wyoming.
---

# Chaîne vocale locale pour Home Assistant

## Quand l'utiliser

On demande une transcription ou une synthèse vocale qui tourne sur sa propre
machine, sans cloud et sans GPU, et qui se branche dans Home Assistant. Le
dépôt `jsapede/ha-local-voice` contient l'installation complète.

## Ce qu'il faut savoir avant de commencer

Home Assistant ne consomme pas d'API OpenAI pour la voix : il parle Wyoming, un
protocole par événements sur TCP. Une transcription exposée en `POST /v1/audio/
transcriptions` ne se branche pas telle quelle. Il faut un serveur Wyoming, ou
un pont qui le simule.

Deux moteurs seulement tiennent le temps réel sur un CPU de bureau sans GPU :
Parakeet TDT 0.6B en transcription, Pocket TTS en synthèse. Qwen3-TTS rend une
voix plus naturelle et coûte un facteur 3 sur ce même matériel.

## Installation

```sh
git clone https://github.com/jsapede/ha-local-voice.git
cd ha-local-voice
sudo ./install.sh
/opt/ha-voice/venv/bin/python /opt/ha-voice/scripts/selftest.py
```

`install.sh` est idempotent et accepte `--asr` ou `--tts`. Tout s'installe sous
`/opt/ha-voice`.

## Vérifier, ne pas supposer

`systemctl is-active` ne prouve pas qu'un service répond. Le contrôle qui vaut
est `scripts/selftest.py` : il interroge les deux services en Wyoming, demande
une phrase au TTS, renvoie l'audio au STT et vérifie que le texte revient.

Dans Home Assistant, `conversation.process` avec `return_response` donne le
texte exact qui partira au TTS, sans jouer de son. C'est la façon de mesurer la
longueur des réponses d'un agent vocal.

## Décisions et pièges

Le nombre de threads du STT se règle à 2, jamais au nombre de vCPU : dans un
conteneur LXC, ONNX Runtime réserve tout le cpuset et devient plus lent.

`supports_synthesize_streaming` reste à `False`. À `True`, l'application Android
Companion reçoit un WAV de taille inconnue et ne lit rien, alors que le test de
voix de l'interface fonctionne.

`wyoming-onnx-asr` n'existe pas sur PyPI, il s'installe depuis son tag GitHub.

Sur le matériel de référence, Vulkan et OpenVINO GPU sont plus lents que le CPU,
y compris pour l'iGPU. Ces mesures ne se transposent pas à un autre matériel :
mesurer avant de conclure.

## Adapter la compilation

`scripts/build_nemo_asr.sh --preset cpu-asr` produit un binaire autonome
(AVX2 selon le CPU), `--preset vulkan-asr` une version GPU. Ce binaire ne parle
pas Wyoming : il sert au diagnostic ou à une API compatible OpenAI.

`scripts/install_qwen_tts.sh` installe Qwen3-TTS et son pont Wyoming, à
condition que le CPU tienne le facteur temps réel.

## Références du dépôt

`README.md` pour la vue d'ensemble, `docs/home-assistant.md` pour le branchement,
`docs/cookbook.md` pour les recettes, `docs/benchmarks-igpu.md` pour les mesures
matérielles, `AGENTS.md` pour une installation autonome par un agent.
