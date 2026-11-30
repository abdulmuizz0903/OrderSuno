"""One interface for transcription, so the provider is a setting, not a rewrite."""

from __future__ import annotations

from typing import Protocol

import numpy as np
from pydantic import BaseModel


class Transcript(BaseModel):
    text: str
    language: str | None = None  # as detected by the provider
    confidence: float | None = None  # only if the provider returns one
    latency_ms: int = 0
    provider: str = ""
    failed: bool = False  # the provider errored: the speaker still said something


class TranscriptionService(Protocol):
    name: str

    async def transcribe(self, samples: np.ndarray, keyterms: list[str]) -> Transcript: ...


# Words that carry no order on their own. Kept only if they answer an
# operator question ("spicy chalega?" → "haan").
FILLERS = {"hmm", "hm", "acha", "achha", "accha", "ok", "okay", "haan", "han", "ha", "ji", "haanji", "nahi",
           "nahin", "no", "yes", "uh", "um", "huh", "हाँ", "हां", "हम्म", "अच्छा", "जी", "नहीं"}

# Whisper's well-known inventions on silence or noise.
HALLUCINATIONS = ("thank you for watching", "thanks for watching", "subscribe", "subtitles by",
                  "transcribed by", "amara.org", "please like", "www.", "copyright")


def is_filler(text: str) -> bool:
    words = [w.strip(".,!?।").lower() for w in text.split()]
    words = [w for w in words if w]
    return not words or all(w in FILLERS for w in words)


def clean(text: str) -> str:
    text = " ".join(text.split())
    low = text.lower()
    if any(h in low for h in HALLUCINATIONS):
        return ""
    return text
