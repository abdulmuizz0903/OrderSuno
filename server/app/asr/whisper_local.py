"""Basic-mode transcription: Whisper on this machine, no key needed.

faster-whisper (CTranslate2, int8 on CPU). The model loads once in the
background at startup. Menu keyterms go in as the initial prompt, which
nudges Whisper toward "bun maska" over "bun mask a".
"""

from __future__ import annotations

import asyncio
import logging
import threading
import time

import numpy as np

from ..config import settings
from .base import Transcript, clean

log = logging.getLogger(__name__)


class WhisperProvider:
    name = "whisper"

    def __init__(self) -> None:
        self._model = None
        self._error: str | None = None
        self._load_lock = threading.Lock()
        self._run_lock = threading.Lock()  # one decode at a time; it is CPU bound

    @property
    def ready(self) -> bool:
        return self._model is not None

    @property
    def error(self) -> str | None:
        return self._error

    def load(self) -> None:
        with self._load_lock:
            if self._model is not None:
                return
            try:
                from faster_whisper import WhisperModel

                started = time.perf_counter()
                self._model = WhisperModel(
                    settings.whisper_model,
                    device=settings.whisper_device,
                    compute_type=settings.whisper_compute_type,
                    download_root=str(settings.whisper_dir),
                )
                self._error = None
                log.info("Whisper %s loaded in %.1f s", settings.whisper_model, time.perf_counter() - started)
            except Exception as exc:  # no network on first run, bad model name...
                self._error = f"Local Whisper could not load: {exc}"
                log.exception("Whisper failed to load")
                raise

    def _run(self, samples: np.ndarray, keyterms: list[str]) -> Transcript:
        self.load()
        started = time.perf_counter()
        prompt = ", ".join(keyterms[:40])
        with self._run_lock:
            segments, info = self._model.transcribe(
                samples,
                language=settings.whisper_language or None,
                initial_prompt=prompt or None,
                beam_size=1,
                condition_on_previous_text=False,
                without_timestamps=True,
                vad_filter=False,
                max_new_tokens=60,  # a counter turn is short; this stops repetition loops
            )
            text = " ".join(s.text.strip() for s in segments)
        return Transcript(
            text=clean(text),
            language=getattr(info, "language", None),
            confidence=getattr(info, "language_probability", None),
            latency_ms=int((time.perf_counter() - started) * 1000),
            provider=f"whisper-{settings.whisper_model}",
        )

    async def transcribe(self, samples: np.ndarray, keyterms: list[str]) -> Transcript:
        return await asyncio.to_thread(self._run, samples, keyterms)


whisper = WhisperProvider()
