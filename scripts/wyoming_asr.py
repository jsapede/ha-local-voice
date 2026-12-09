#!/usr/bin/env python3
"""Wyoming ASR server for Parakeet TDT 0.6B v3, ONNX Runtime + OpenVINO on CPU.

Home Assistant does not consume an OpenAI transcription endpoint: it speaks the
Wyoming protocol. This script serves that protocol and reuses the
`wyoming-onnx-asr` handler, replacing only model loading: the upstream package
forces `CPUExecutionProvider` and sets no thread count, which produces the
slowest configuration in our measurements.

The configuration here (OpenVINO plugin, CPU device, int8, 2 threads) was the
fastest measured on an i5-9500T: 614 ms for 10 s of audio, against 1 521 ms for
NeMo-Speech.cpp. Details in `docs/measurements.md`.

Environment variables:
    ASR_URI        Wyoming listen address   (default tcp://<ASR_HOST>:<ASR_PORT>)
    ASR_HOST       listen address           (default 0.0.0.0)
    ASR_PORT       listen port              (default 10300)
    ASR_MODEL_DIR  model directory          (default /opt/ha-voice/models)
    ASR_THREADS    ONNX Runtime threads     (default 2)
    ASR_DEVICE     OpenVINO device          (default CPU)
    ASR_LOG_LEVEL  logging level            (default INFO)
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

URI = os.environ.get(
    "ASR_URI",
    "tcp://%s:%s"
    % (os.environ.get("ASR_HOST", "0.0.0.0"), os.environ.get("ASR_PORT", "10300")),
)
MODEL_DIR = os.environ.get("ASR_MODEL_DIR", "/opt/ha-voice/models")
THREADS = int(os.environ.get("ASR_THREADS", "2"))
DEVICE = os.environ.get("ASR_DEVICE", "CPU")
LOG_LEVEL = os.environ.get("ASR_LOG_LEVEL", "INFO").upper()

# The 25 European languages advertised on the model card.
LANGUAGES = [
    "en", "es", "fr", "de", "bg", "hr", "cs", "da", "nl", "et", "fi", "el",
    "hu", "it", "lv", "lt", "mt", "pl", "pt", "ro", "sk", "sl", "sv", "ru", "uk",
]


def session_options() -> ort.SessionOptions:
    """ONNX session pinned to the OpenVINO plugin, CPU device, N threads."""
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
        raise SystemExit(f"OpenVINO device {DEVICE} not found")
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
                        description="Parakeet TDT 0.6B v3 (25 European languages)",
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
        level=LOG_LEVEL, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    model = onnx_asr.load_model(
        MODEL,
        path=os.path.join(MODEL_DIR, MODEL),
        quantization="int8",
        sess_options=session_options(),
    )
    server = AsyncServer.from_uri(URI)
    logging.info("Ready on %s - %s, int8, %d threads", URI, DEVICE, THREADS)
    await server.run(
        partial(NemoAsrEventHandler, wyoming_info(), {"multi": model}, asyncio.Lock())
    )


if __name__ == "__main__":
    asyncio.run(main())
