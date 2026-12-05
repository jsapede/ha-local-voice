# Accélérateurs matériels : mesures sur iGPU et mise en garde

Toutes les valeurs de cette page viennent d'un i5-9500T avec son iGPU UHD 630,
sous Debian 13, dans un conteneur LXC non privilégié. **Elles ne prédisent rien
pour un autre processeur, un autre iGPU ou un GPU dédié.** Un UHD 630 date de
2017 et partage la mémoire du système ; une carte récente ou un NPU change
complètement le rapport de force. Ce qui suit sert à savoir quoi mesurer, pas à
conclure à votre place.

## Le résultat, en une phrase

Sur ce matériel, les trois accélérateurs testés perdent contre le CPU. Ce n'est
pas une loi générale, c'est une mesure locale répétée sur deux moteurs
différents.

## Transcription : NeMo-Speech.cpp

| Backend | Extrait court (rtfx) | Extrait long (rtfx) | Lecture |
|---|---|---|---|
| CPU, AVX2 | 3,71 à 3,87 | idem | référence |
| Vulkan (UHD 630) | 2,78 | 2,31 | plus lent, et l'écart grandit avec la durée |

Le facteur temps réel est le rapport entre la durée d'audio et le temps de
calcul : plus il est élevé, plus c'est rapide. Vulkan passe devant sur les
premières centaines de millisecondes, le temps de transférer les tampons, puis
perd à mesure que le flux grandit.

## Transcription : ONNX Runtime

| Backend | Résultat |
|---|---|
| CPU, plugin OpenVINO, int8 | 614 ms pour 10 s d'audio (facteur 8,07) |
| GPU, plugin OpenVINO | compile, transcrit correctement, reste derrière le CPU |

Faire apparaître le device GPU demande un driver Intel legacy posé à la main :
les drivers récents ont abandonné Gen9. Une fois installé, le device se comporte
normalement et donne des transcriptions justes. Simplement, il ne va pas plus
vite.

## Synthèse : Qwen3-TTS avec Vulkan

| Backend | Temps par trame | Facteur temps réel |
|---|---|---|
| CPU | 110 ms | 3,15 |
| Vulkan (UHD 630) | 197 ms | 5,02 |

Un décodeur autoregressif enchaîne des petites opérations dépendantes les unes
des autres. Un iGPU n'a pas la puissance de calcul brut pour compenser le coût
de lancement de chaque opération. Sur un GPU dédié, le rapport s'inverse
probablement, mais ce n'est pas mesuré ici.

## Ce que ces chiffres ne disent pas

Ils ne disent rien d'un CPU plus récent, où AVX-512 et un cache plus large
peuvent rapprocher le CPU du GPU. Ils ne disent rien d'un NPU, absent de cette
machine (`/dev/accel` n'existe pas). Ils ne disent rien d'un GPU dédié.

Les seuls chiffres qui comptent pour votre installation sont ceux que vous
mesurez chez vous. Prenez le même fichier audio, lancez les deux backends, trois
passes chacun, et comparez les temps médians. Un écart inférieur à 15 % n'est pas
un résultat, c'est du bruit.

## Comment mesurer chez vous

Transcription, avec le binaire compilé par `scripts/build_nemo_asr.sh` :

```sh
nemo-speech bench asr test.wav --model parakeet-tdt --device cpu --repetitions 3 --json
nemo-speech bench asr test.wav --model parakeet-tdt --device vulkan --repetitions 3 --json
```

Lisez `rtfx` et `latency_ms` dans le JSON. Ignorez `load_ms` : il dépend du cache
disque et fausse la comparaison.

Préparez l'audio en PCM 16 kHz mono, c'est ce que les deux moteurs attendent :

```sh
ffmpeg -i entree.ogg -ar 16000 -ac 1 -c:a pcm_s16le test.wav
```

Pour la synthèse, chronométrez l'appel HTTP et divisez par la durée du WAV
obtenu :

```sh
time curl -s -X POST http://127.0.0.1:8090/tts -F "text=une phrase de test" -o sortie.wav
ffprobe -v error -show_entries format=duration -of csv=p=0 sortie.wav
```

Le quotient donne le facteur temps réel. En dessous de 1, la synthèse est plus
lente que la parole : le dialogue devient pénible quel que soit le matériel.

## Si votre GPU gagne

Rien à changer côté Home Assistant : le pont Wyoming reste identique, seul le
backend du moteur change. Pour NeMo-Speech.cpp, ajoutez `--device vulkan` au
lieu de `--device cpu`. Pour Qwen3-TTS, remplacez `--device CPU` par le backend
GPU dans `systemd/qwen-tts.service`, puis redémarrez.
