# STT - Parakeet TDT 0.6B v3 int8 / OpenVINO CPU
# Build context: the repository root (dockerfile: docker/asr/Dockerfile)
FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    ASR_HOST=0.0.0.0 \
    ASR_PORT=10300 \
    ASR_DEVICE=CPU \
    ASR_THREADS=2 \
    ASR_MODEL_DIR=/models

# git: wyoming-onnx-asr is not published on PyPI.
# libgomp1: onnxruntime OpenMP runtime.
RUN apt-get update \
 && apt-get install -y --no-install-recommends git libgomp1 \
 && rm -rf /var/lib/apt/lists/*

# Same versions as install.sh, measured in production.
RUN pip install \
      "onnx-asr==0.10.1" \
      "onnxruntime==1.32.0" \
      "onnxruntime-ep-openvino==1.8.1" \
      "wyoming==1.12.0" \
      "git+https://github.com/tboby/wyoming-onnx-asr@v0.5.0"

COPY scripts/wyoming_asr.py /opt/ha-voice/scripts/wyoming_asr.py
WORKDIR /opt/ha-voice

EXPOSE 10300
CMD ["python", "/opt/ha-voice/scripts/wyoming_asr.py"]
