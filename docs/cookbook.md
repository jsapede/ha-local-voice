# Cookbook

Recettes courtes pour les cas qui reviennent. Chaque commande suppose une
installation dans `/opt/ha-voice` et un shell root sur la machine qui héberge
les modèles.

## Voir ce qui tourne

```sh
systemctl status wyoming-asr pocket-tts wyoming-pocket-tts --no-pager
ss -lntp | grep -E ':10300|:10200|:8090'
journalctl -u wyoming-pocket-tts -n 30 --no-pager
```

## Changer la voix

Pocket TTS ne publie qu'une voix française, `estelle`. Pour une autre langue,
le modèle et la voix changent ensemble :

```sh
# dans systemd/pocket-tts.service, remplacez les deux options
--language german --default-voice juergen
```

Puis, dans `systemd/wyoming-pocket-tts.service`, alignez `POCKET_VOICE` sur le
nouveau nom et déclarez la langue du `TtsVoice` (`languages=["de"]`). Un nom de
voix inconnu fait échouer le serveur au démarrage, pas à la première requête.

Pour le français avec une voix clonée, exportez d'abord l'échantillon :

```sh
/opt/ha-voice/pocket-tts/pocket-tts export-voice ma-voix.wav ma-voix.safetensors
```

puis passez `--default-voice /opt/ha-voice/ma-voix.safetensors`.

## Déplacer un port

Trois endroits à garder cohérents : l'option d'écoute du serveur, la variable
`WYOMING_URI` du pont, et l'entrée Wyoming dans Home Assistant.

```sh
systemctl edit wyoming-pocket-tts   # WYOMING_URI=tcp://0.0.0.0:10201
systemctl restart wyoming-pocket-tts
```

Ajoutez ensuite une nouvelle entrée Wyoming côté Home Assistant, puis retirez
l'ancienne. Une entrée désactivée qui pointe vers un port fermé remplit le
journal d'erreurs toutes les quelques minutes.

## Remplacer Pocket TTS par Qwen3-TTS

À ne faire que si votre CPU tient le facteur 1. Sur le matériel de référence,
Qwen produit 4,3 s d'audio en 13 s.

```sh
sudo /opt/ha-voice/src/scripts/install_qwen_tts.sh
```

Les deux moteurs veulent le port 10200 et le pont Wyoming porte le même nom.
Désactivez d'abord l'ancien, sinon `systemd` refuse de lier le port :

```sh
systemctl disable --now wyoming-pocket-tts
```

Côté Home Assistant, l'entité change de nom (`tts.qwen3_tts` au lieu de
`tts.pocket_tts`) : rattachez-la au pipeline. Le retour en arrière reprend les
deux commandes dans l'autre sens.

## Compiler NeMo-Speech.cpp

```sh
sudo /opt/ha-voice/src/scripts/build_nemo_asr.sh --list
sudo /opt/ha-voice/src/scripts/build_nemo_asr.sh --preset cpu-asr
sudo /opt/ha-voice/src/scripts/build_nemo_asr.sh --preset vulkan-asr
```

Le binaire sort dans `build/<preset>/bin/`. Il ne parle pas Wyoming : c'est un
outil de diagnostic ou une API compatible OpenAI, pas le chemin utilisé par
Home Assistant. Pour le brancher malgré tout, il faut un pont, et vous perdez
l'intérêt de l'opération sur un CPU modeste.

## Changer le nombre de threads du STT

```sh
systemctl edit wyoming-asr   # Environment=ASR_THREADS=3
systemctl restart wyoming-asr
```

Ne mettez jamais le nombre de vCPU. Dans un conteneur LXC, ONNX Runtime réserve
tout le cpuset et les performances chutent : mesuré 707 ms à 2 threads contre
1 043 ms à 4 sur le même audio.

## Vérifier après une modification

```sh
/opt/ha-voice/venv/bin/python /opt/ha-voice/src/scripts/selftest.py
```

Le script échoue si l'un des deux services ne répond pas, si le TTS ne rend pas
d'audio, ou si la transcription ne retrouve rien. C'est le contrôle à lancer
avant de dire qu'une modification est terminée.

## Repartir de zéro

```sh
systemctl disable --now wyoming-asr pocket-tts wyoming-pocket-tts wyoming-qwen-tts qwen-tts
rm -rf /opt/ha-voice
rm -f /etc/systemd/system/{wyoming-asr,pocket-tts,wyoming-pocket-tts,qwen-tts,wyoming-qwen-tts}.service
systemctl daemon-reload
```

Supprimez ensuite les deux entrées Wyoming côté Home Assistant. Les fichiers
sont tous sous `/opt/ha-voice`, rien d'autre n'est écrit sur le système.

## Le disque se remplit

Le modèle de transcription pèse 640 Mo, le venv 359 Mo, Pocket TTS 24 Mo plus
son modèle téléchargé dans `hf-cache`. Si vous avez testé Qwen, ses poids
occupent 855 Mo de plus dans `qwentts-models`. Supprimez ce dossier si vous ne
l'utilisez pas :

```sh
du -sh /opt/ha-voice/*
rm -rf /opt/ha-voice/qwentts-models
```
