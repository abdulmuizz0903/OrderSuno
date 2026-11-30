"""Local model files: fetched once (at Docker build, or on first start)."""

from __future__ import annotations

import logging
import threading
import urllib.request
from pathlib import Path

from ..config import settings

log = logging.getLogger(__name__)

_RELEASES = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
FILES = {
    "silero_vad.onnx": f"{_RELEASES}/asr-models/silero_vad.onnx",
    # CAM++ speaker embeddings trained on VoxCeleb (many accents, English and Indian).
    "speaker.onnx": f"{_RELEASES}/speaker-recongition-models/3dspeaker_speech_campplus_sv_en_voxceleb_16k.onnx",
}


def ensure_files() -> None:
    settings.models_dir.mkdir(parents=True, exist_ok=True)
    for name, url in FILES.items():
        path: Path = settings.models_dir / name
        if path.exists() and path.stat().st_size > 0:
            continue
        log.info("Downloading %s", name)
        tmp = path.with_suffix(".part")
        urllib.request.urlretrieve(url, tmp)
        tmp.replace(path)


class Models:
    def __init__(self) -> None:
        self._embedder = None
        self._lock = threading.Lock()

    def embedder(self):
        with self._lock:
            if self._embedder is None:
                from .speakers import Embedder

                ensure_files()
                self._embedder = Embedder()
            return self._embedder

    def status(self) -> dict:
        return {
            "vad": settings.vad_model_path.exists(),
            "speaker": settings.speaker_model_path.exists(),
        }


models = Models()


if __name__ == "__main__":  # python -m app.pipeline.models  (Docker build step)
    logging.basicConfig(level=logging.INFO)
    ensure_files()
    from ..asr.whisper_local import whisper

    whisper.load()
    print("Models ready in", settings.models_dir)
