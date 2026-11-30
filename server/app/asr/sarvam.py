"""Smart-mode transcription: Sarvam Saaras v4 over REST, one call per turn.

codemix mode returns English words in English and Indic words in their own
script ("दो chai"); the reducers read both. Menu names go in as keyterms.
"""

from __future__ import annotations

import time

import numpy as np

from ..config import settings
from ..pipeline.audio import float_to_wav
from .base import Transcript, clean

_client = None
_client_key = ""


def _get_client():
    global _client, _client_key
    if _client is None or _client_key != settings.sarvam_api_key:
        from sarvamai import AsyncSarvamAI

        _client = AsyncSarvamAI(api_subscription_key=settings.sarvam_api_key)
        _client_key = settings.sarvam_api_key
    return _client


class SarvamProvider:
    name = "sarvam"

    async def transcribe(self, samples: np.ndarray, keyterms: list[str]) -> Transcript:
        started = time.perf_counter()
        response = await _get_client().speech_to_text.transcribe(
            file=("turn.wav", float_to_wav(samples), "audio/wav"),
            model=settings.sarvam_asr_model,
            mode=settings.sarvam_asr_mode,
            language_code="unknown",  # auto-detect Hindi, Bengali, English...
            keyterms=keyterms[:50] or None,
        )
        return Transcript(
            text=clean(response.transcript or ""),
            language=response.language_code,
            confidence=response.language_probability,
            latency_ms=int((time.perf_counter() - started) * 1000),
            provider=f"sarvam-{settings.sarvam_asr_model}",
        )


sarvam = SarvamProvider()
