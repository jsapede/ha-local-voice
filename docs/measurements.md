# Mesures et choix techniques

Toutes les valeurs viennent de mesures faites sur un i5-9500T (4 vCPU, 8 Go,
Debian 13, LXC non privilégié), sans GPU et sans NPU. Elles ne se transposent
pas telles quelles à un autre processeur.

## Transcription : Parakeet TDT 0.6B v3

Extraits de 10 secondes, quantification int8, plugin OpenVINO sur CPU, par
nombre de threads ONNX Runtime :

| Threads | Extrait 1 | Extrait 2 |
|---|---|---|
| 1 | 1 284 ms | 2 880 ms |
| 2 | 707 ms | 1 658 ms |
| 3 | 776 ms | 1 484 ms |
| 4 | 1 043 ms | 1 926 ms |

Deux threads donnent le meilleur temps tout en laissant deux cœurs aux autres
conteneurs. Ne mettez jamais le nombre de vCPU : ONNX Runtime échoue à placer ses
threads dans un cgroup LXC et prend tout le cpuset.

Comparaison des runtimes sur le même extrait :

| Runtime | Temps | Facteur temps réel |
|---|---|---|
| NeMo-Speech.cpp, CPU | 1 521 ms | 3,7 |
| ONNX Runtime + OpenVINO int8, 2 threads | 614 ms | 8,07 |

Le chargement du modèle prend 11,7 s. En service, sur un vocal court : 535, 561
et 577 ms.

### Pourquoi OpenVINO sur CPU

Le plugin ne change pas le jeu d'instructions, il fusionne le graphe. Sur CPU il
donne 41 % de mieux que ONNX Runtime seul au-delà de 5 secondes d'audio, à
égalité en dessous. Sur l'iGPU (UHD 630), le device GPU se compile et transcrit
correctement mais reste derrière le CPU. Le NPU n'existe pas sur cette machine,
`/dev/accel` est absent.

## Synthèse : Pocket TTS 100M

Même phrase de 68 caractères, voix `estelle`, modèle `french` standard :

| Configuration | Temps | Audio produit | Facteur temps réel |
|---|---|---|---|
| CLI, sans quantization | 3 459 ms | 5 840 ms | 1,69 |
| CLI, `french_24l` | 13 426 ms | 5 680 ms | 0,42 |
| Serveur résident, sans quantization | 1 923 ms | 2,92 s | 1,52 |
| Serveur résident, `--quantize` | 1 195 ms | 2,92 s | 2,44 |
| Pont Wyoming complet | 1 755 ms | 3,56 s | 2,03 |

La variante `french_24l` double le nombre de couches et coûte quatre fois plus
cher par pas de génération. À l'écoute, elle ne change pas le timbre, seulement
des détails de prosodie. Écartée.

Le mode résident gagne sur le CLI parce que le modèle reste chargé entre les
requêtes. C'est la raison d'être des unités systemd : un binaire relancé à chaque
appel repaie le chargement.

Aucun support OpenVINO dans Pocket TTS, le dépôt n'en contient pas une seule
occurrence. L'int8 est le seul levier disponible, il apporte 38 %.

## Ce qui a été écarté, et pourquoi

**Qwen3-TTS 0.6B.** Meilleur rendu français de la série d'essais, mais un RTF de
3,0 à 3,2 sur ce CPU : 13 secondes de calcul pour 4,3 secondes d'audio. Le
découpage par phrase, le rognage des silences, la respiration fixe et deux
instances en parallèle n'ont pas sorti de ce plafond, la dernière piste
apportant 7 % de débit pour le double de mémoire.

**Piper, Kokoro, Supertonic.** Plus rapides, mais écartés à l'écoute : accent et
liaisons jugés mauvais en français. Kokoro ne propose qu'une voix française,
notée B-, entraînée sur moins de 11 heures.

**Soprano et LinnetTTS.** Anglais seulement. LinnetTTS ne publie pas non plus
l'encodeur qui crée une voix à partir d'un enregistrement.

**Conversion de voix (RVC, OpenVoice).** Un convertisseur transfère le timbre et
conserve la prosodie et la prononciation du moteur source : les défauts de
départ traversent la conversion.

**Vulkan et OpenVINO GPU.** Trois mesures convergentes sur cette machine : le
backend Vulkan pour l'ASR (rtfx 2,31 contre 3,71 en CPU), OpenVINO GPU pour
l'ASR, Vulkan pour un décodeur TTS (197 ms par trame contre 110 en CPU). Quand
les trois perdent, l'accélérateur n'est pas le bon levier.

## Le pont Wyoming

Pocket TTS expose `POST /tts` en multipart et rend un WAV complet en 24 kHz mono
16 bits. Le pont le convertit en événements Wyoming : `AudioStart`, des
`AudioChunk` de 8 Ko, `AudioStop`.

Pas de découpage par phrase, contrairement à ce qu'exigeait Qwen : à 2,4 fois le
temps réel, la latence vient de la génération complète et non de son
ordonnancement. Découper abîmerait la prosodie sans rien gagner.

`supports_synthesize_streaming` reste à `False`. Avec ce drapeau à `True`, Home
Assistant sert un WAV dont l'en-tête annonce une taille inconnue. L'application
Android Companion refuse alors de le lire : au logcat, `tts-start` est suivi de
`run-end` trois millisecondes plus tard, sans `tts-end` ni trace de lecture. Le
test de voix de l'interface web fonctionne pourtant dans cette configuration,
d'où la confusion possible.
