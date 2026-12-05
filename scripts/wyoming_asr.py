#!/usr/bin/env python3
"""Serveur Wyoming d'ASR — Parakeet TDT 0.6B v3, ONNX Runtime + OpenVINO CPU.

Home Assistant ne consomme pas un endpoint OpenAI pour la transcription : il
parle le protocole Wyoming. Ce script sert ce protocole et réutilise le
handler de `wyoming-onnx-asr`, en ne remplaçant que le chargement du modèle :
le paquet officiel force `CPUExecutionProvider` et ne règle aucun thread, ce
qui donne la configuration la plus lente des mesures.

La configuration retenue ici (plugin OpenVINO, device CPU, int8, 2 threads)
est la plus rapide mesurée sur un i5-9500T : 614 ms pour 10 s d'audio, contre
1 521 ms pour NeMo-Speech.cpp. Le détail des mesures est dans
`docs/measurements.md`.

Variables d'environnement :
    ASR_URI        écoute Wyoming        (défaut tcp://0.0.0.0:10300)
    ASR_MODEL_DIR  dossier des modèles   (défaut /opt/ha-voice/models)
    ASR_THREADS    threads ONNX Runtime  (défaut 2)
    ASR_DEVICE     device OpenVINO       (défaut CPU)
"""

import asyncio
import logging
import os
from functools import partial

import onnx_asr
import onnxruntime as ort
import onnxruntime_ep_openvino as ovep
from wyoming.info import AsrModel, AsrProgram, Attribution, Info
from wyoming.server import AsyncServer
from wyoming_onnx_asr.handler import NemoAsrEventHandler

MODEL = "nemo-parakeet-tdt-0.6b-v3"

URI = os.environ.get("ASR_URI", "tcp://0.0.0.0:10300")
MODEL_DIR = os.environ.get("ASR_MODEL_DIR", "/opt/ha-voice/models")
THREADS = int(os.environ.get("ASR_THREADS", "2"))
DEVICE = os.environ.get("ASR_DEVICE", "CPU")

# Les 25 langues européennes annoncées par la carte du modèle.
LANGUAGES = [
    "en", "es", "fr", "de", "bg", "hr", "cs", "da", "nl", "et", "fi", "el",
    "hu", "it", "lv", "lt", "mt", "pl", "pt", "ro", "sk", "sl", "sv", "ru", "uk",
]


def session_options() -> ort.SessionOptions:
    """Session ONNX fixée sur le plugin OpenVINO, device CPU, N threads."""
    so = ort.SessionOptions()
    so.intra_op_num_threads = THREADS
    so.inter_op_num_threads = 1
    ort.register_execution_provider_library("openvino_ep", ovep.get_library_path())
    devices = [
        d
        for d in ort.get_ep_devices()
        if d.ep_name == ovep.get_ep_name() and d.ep_metadata.get("ov_device") == DEVICE
    ]
    if not devices:
        raise SystemExit(f"device OpenVINO {DEVICE} introuvable")
    so.add_provider_for_devices(devices, {})
    return so


def wyoming_info() -> Info:
    return Info(
        asr=[
            AsrProgram(
                name="onnx-asr",
                description=f"Parakeet TDT 0.6B v3 int8 / OpenVINO {DEVICE} / {THREADS} threads",
                attribution=Attribution(
                    name="istupakov", url="https://github.com/istupakov/onnx-asr"
                ),
                installed=True,
                version="1.0",
                models=[
                    AsrModel(
                        name=MODEL,
                        description="Parakeet TDT 0.6B v3 (25 langues européennes)",
                        attribution=Attribution(
                            name="NVIDIA",
                            url="https://huggingface.co/nvidia/parakeet-tdt-0.6b-v3",
                        ),
                        installed=True,
                        languages=LANGUAGES,
                        version="v3",
                    )
                ],
            )
        ]
    )


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    model = onnx_asr.load_model(
        MODEL,
        path=os.path.join(MODEL_DIR, MODEL),
        quantization="int8",
        sess_options=session_options(),
    )
    server = AsyncServer.from_uri(URI)
    logging.info("Ready on %s — %s, int8, %d threads", URI, DEVICE, THREADS)
    await server.run(
        partial(NemoAsrEventHandler, wyoming_info(), {"multi": model}, asyncio.Lock())
    )


if __name__ == "__main__":
    asyncio.run(main())
