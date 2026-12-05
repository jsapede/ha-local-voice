# Instructions pour un agent

Ce fichier s'adresse à un agent automate qui doit installer, adapter ou
diagnostiquer cette chaîne vocale sans intervention humaine. Lisez-le avant
d'exécuter quoi que ce soit.

## Ce que le dépôt installe, et où

Tout va sous `/opt/ha-voice`. Rien n'est écrit ailleurs sauf les unités dans
`/etc/systemd/system` et les paquets système installés par `apt`.

| Chemin | Contenu |
|---|---|
| `/opt/ha-voice/venv` | Python 3 avec onnx-asr, wyoming, onnxruntime |
| `/opt/ha-voice/models` | Parakeet TDT 0.6B v3, 640 Mo |
| `/opt/ha-voice/pocket-tts` | binaire Rust Pocket TTS |
| `/opt/ha-voice/scripts` | les deux serveurs Wyoming et l'autotest |
| `/opt/ha-voice/src` | ce dépôt, copié |

## Vérifications préalables obligatoires

Exécutez ces contrôles et arrêtez-vous si l'un échoue. Ne supposez pas, lisez la
sortie.

```sh
grep -qm1 avx2 /proc/cpuinfo && echo AVX2_OK || echo AVX2_ABSENT
free -m | awk '/Mem:/{print "RAM_MB=" $7}'
df -m /opt 2>/dev/null | awk 'NR==2{print "DISK_FREE_MB=" $4}' || df -m / | awk 'NR==2{print "DISK_FREE_MB=" $4}'
id -u
ss -lntp | grep -E ':10300|:10200|:8090'
```

Seuils : 1 500 Mo de disque libre, 1 500 Mo de RAM disponible, AVX2 présent, uid
à 0. Un port déjà occupé signifie qu'une installation précédente tourne encore :
désactivez-la avant de continuer, ne tuez pas le processus à l'aveugle.

## Installation

```sh
cd /opt/ha-voice/src
./install.sh
```

Le script est idempotent. Il installe les paquets, crée le venv, télécharge les
modèles, copie les unités et active les services. Comptez cinq à dix minutes
selon le débit, dont 640 Mo de modèle.

Pour une moitié seulement : `./install.sh --asr` ou `./install.sh --tts`.

## Vérification obligatoire après installation

```sh
/opt/ha-voice/venv/bin/python /opt/ha-voice/src/scripts/selftest.py
```

Cette commande doit afficher `OK : chaîne complète opérationnelle`. Elle teste
les deux services en protocole Wyoming, demande une phrase au TTS, puis renvoie
l'audio au STT et vérifie qu'un texte revient. Un échec ici interdit de déclarer
l'installation réussie, même si `systemctl` affiche `active` : un service peut
tourner et ne rien servir.

## Choix du moteur, et comment les adapter

**Transcription.** `onnx-asr` avec le plugin OpenVINO est le défaut et le plus
rapide sur CPU. NeMo-Speech.cpp existe en option pour disposer d'un binaire
autonome, il ne parle pas Wyoming :

```sh
./scripts/build_nemo_asr.sh --list
./scripts/build_nemo_asr.sh --preset cpu-asr     # AVX2, selon le CPU
./scripts/build_nemo_asr.sh --preset vulkan-asr  # GPU Vulkan
```

**Synthèse.** Pocket TTS est le défaut, il produit l'audio plus vite que le
temps réel sur un CPU de bureau. Qwen3-TTS rend une voix plus naturelle mais
coûte un facteur 3 sur ce même matériel :

```sh
./scripts/install_qwen_tts.sh
systemctl disable --now wyoming-pocket-tts   # libère le port 10200
```

Les deux moteurs de synthèse écoutent sur 10200 : ils sont exclusifs.

## Pièges vérifiés, ne les redécouvrez pas

`wyoming-onnx-asr` n'est pas sur PyPI. Il s'installe depuis son tag GitHub, ce
que fait déjà `install.sh`. Une installation par `pip install wyoming-onnx-asr`
échoue.

Un venv déplacé ne fonctionne plus : ses scripts portent des chemins absolus dans
leur shebang. Recréez-le au lieu de le déplacer.

Dans un conteneur LXC, ONNX Runtime échoue à placer ses threads et affiche
`pthread_setaffinity_np failed ... mask: {3}`. Le message est sans effet sur le
résultat, mais mettez `ASR_THREADS=2`, jamais le nombre de vCPU.

Le binaire Pocket TTS standard exige AVX2. Sur un CPU plus ancien, prenez
l'archive `-v2` dans les releases du projet et ajustez `POCKET_ARCHIVE` dans
`install.sh`. Sans cela, le service meurt sur `Illegal instruction`.

`supports_synthesize_streaming` doit rester `False`. À `True`, Home Assistant
sert un WAV de taille inconnue que l'application Android Companion refuse de
lire, alors que le test de voix de l'interface web fonctionne. Le symptôme est
trompeur.

## Ce que vous ne devez pas faire

Ne modifiez pas le code des projets tiers (onnx-asr, wyoming-onnx-asr, Pocket
TTS, qwentts.cpp). Toute adaptation passe par les variables d'environnement, les
unités systemd ou les options de ligne de commande.

Ne créez pas de service ou de cron supplémentaire. La chaîne tient en trois
unités.

Ne supposez pas qu'un accélérateur ira plus vite. Sur le iGPU de référence, les
trois backends testés perdent contre le CPU. Mesurez avant de changer quoi que
ce soit, `docs/benchmarks-igpu.md` donne la méthode.

## Rapport attendu

Après une installation ou une modification, rendez les faits bruts : sortie de
`selftest.py`, état des unités, ports en écoute, et toute valeur mesurée avec sa
commande. Une phrase de conclusion sans ces éléments ne prouve rien.
