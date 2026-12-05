# Chaîne vocale locale pour Home Assistant

Transcription et synthèse vocale en local, branchées sur Home Assistant par le
protocole Wyoming. Pas de cloud, pas de GPU, pas de clé API. Deux services
systemd, un script d'installation, un autotest.

Testé sur Debian 13 et Ubuntu 24.04, x86_64 avec AVX2, 2 Go de RAM, 1,5 Go de
disque. Développé sur un i5-9500T (4 vCPU) avec 8 Go.

## Ce que ça installe

| Rôle | Modèle | Runtime | Port Wyoming |
|---|---|---|---|
| STT | Parakeet TDT 0.6B v3 (int8) | ONNX Runtime + OpenVINO, CPU | 10300 |
| TTS | Pocket TTS 100M, voix `estelle` | binaire Rust, CPU | 10200 |

Le STT transcrit 10 secondes d'audio en 614 ms. Le TTS produit l'audio 2,4 fois
plus vite que le temps réel. Les chiffres complets et les essais écartés sont
dans `docs/measurements.md`.

## Installation

```sh
git clone https://github.com/<compte>/ha-local-voice.git
cd ha-local-voice
sudo ./install.sh
```

Tout s'installe sous `/opt/ha-voice`. Relancer le script met à jour sans casser
l'existant. Pour n'installer qu'une moitié :

```sh
sudo ./install.sh --asr
sudo ./install.sh --tts
```

Comptez 640 Mo de téléchargement pour le modèle de transcription et 24 Mo pour
le binaire de synthèse. Le premier démarrage du serveur TTS récupère son modèle
depuis Hugging Face.

## Branchement dans Home Assistant

1. Paramètres, Appareils et services, Ajouter une intégration, **Wyoming**
2. Hôte : l'IP de la machine, port **10300** pour la transcription
3. Même chose avec le port **10200** pour la synthèse
4. Paramètres, Assistants vocaux : rattachez `stt.onnx_asr` et `tts.pocket_tts`
   au pipeline utilisé

La marche à suivre détaillée, avec le réglage de l'agent de conversation pour
qu'il produise des phrases courtes, est dans `docs/home-assistant.md`.

## Vérifier que ça marche

```sh
/opt/ha-voice/venv/bin/python /opt/ha-voice/src/scripts/selftest.py
```

Le script interroge les deux services en Wyoming, demande une phrase au TTS,
puis renvoie l'audio obtenu au STT. Sortie attendue :

```
tcp://127.0.0.1:10200 : TTS pocket-tts | voix estelle | streaming=False
tcp://127.0.0.1:10300 : ASR onnx-asr | langues en,es,fr,de,bg…
TTS : 3.00 s d'audio à 24000 Hz
ASR : « Bonjour, ceci est un test de la chaîne vocale locale. »
OK : chaîne complète opérationnelle
```

## Dépannage

**Le service TTS ne démarre pas, `Illegal instruction`.** Le binaire standard
exige AVX2. Sur un CPU plus ancien, prenez l'archive `-v2` (SSE4.2) dans les
releases de Pocket TTS et ajustez `POCKET_ARCHIVE` dans `install.sh`.

**`pthread_setaffinity_np failed ... mask: {3}` au chargement du modèle.** ONNX
Runtime n'arrive pas à placer ses threads dans un conteneur LXC. Le message est
bruyant mais sans effet : le modèle se charge et les mesures de latence restent
celles attendues. Réglez `ASR_THREADS` sur 2, jamais sur le nombre de vCPU.

**Le dialogue reste muet sur Android alors que le test de voix fonctionne.**
Vérifiez que `supports_synthesize_streaming` vaut `False` dans la réponse
`Describe` du pont. À `True`, Home Assistant sert un WAV dont l'en-tête annonce
une taille inconnue, et l'application Companion refuse de le lire.

**Rien ne sort du premier coup côté HA.** Lisez `/api/error_log` avant de
toucher aux services : l'erreur vient souvent de l'agent de conversation, pas de
la chaîne vocale.

## Ce que le dépôt ne couvre pas

L'accélération matérielle. Aucun des deux projets ne prend OpenVINO pour le TTS,
et sur un iGPU faible les backends Vulkan et OpenVINO GPU mesurés ici sont plus
lents que le CPU. Les chiffres sont dans `docs/measurements.md`.

Le clonage de voix. Pocket TTS le propose, mais l'encodeur n'est pas fourni pour
le français dans le binaire de cette version. Le catalogue français se limite à
`estelle`.

## Arborescence

```
install.sh                     installation complète, idempotente
scripts/wyoming_asr.py         serveur Wyoming de transcription
scripts/wyoming_pocket_tts.py  pont Wyoming vers Pocket TTS
scripts/selftest.py            test bout en bout des deux services
systemd/                       trois unités, une par processus
docs/home-assistant.md         configuration côté Home Assistant
docs/measurements.md           mesures et choix techniques
```

## Crédits et licences

Le code de ce dépôt est sous MIT (voir `LICENSE`). Les composants appelés
gardent leur licence :

- [onnx-asr](https://github.com/istupakov/onnx-asr) (MIT) et le modèle
  [Parakeet TDT 0.6B v3](https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3) de
  NVIDIA (CC-BY-4.0)
- [wyoming-onnx-asr](https://github.com/tboby/wyoming-onnx-asr) (MIT)
- [Pocket TTS](https://github.com/kyutai-labs/pocket-tts) de Kyutai (MIT) et ses
  voix, dont les licences sont détaillées sur
  [kyutai/tts-voices](https://huggingface.co/kyutai/tts-voices)
