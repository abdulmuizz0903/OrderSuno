FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    MODELS_DIR=/app/models \
    DATA_DIR=/data \
    REPLAY_DIR=/data/replays \
    HF_HUB_DISABLE_TELEMETRY=1

WORKDIR /app

COPY requirements.txt .
RUN pip install -r requirements.txt

# Bake the local models into the image (VAD, voice embeddings, Whisper), so
# basic mode works offline and the first order isn't a download. Only the
# files the downloader needs are copied first, to keep this layer cached.
ARG WHISPER_MODEL=small
ENV WHISPER_MODEL=${WHISPER_MODEL}
COPY app/__init__.py app/config.py app/
COPY app/pipeline/__init__.py app/pipeline/models.py app/pipeline/
COPY app/asr/__init__.py app/asr/base.py app/asr/whisper_local.py app/asr/
RUN python -m app.pipeline.models \
    || echo "Model download failed; the server will retry on first start."

COPY app ./app

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
