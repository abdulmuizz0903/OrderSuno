"""Who is speaking: operator, a known customer, or someone new.

Each turn gets a voice embedding (CAM++ via sherpa-onnx, ~30 ms on CPU).
Turns are clustered online against running customer centroids by cosine
similarity. The operator's enrolled voice is checked first and never makes
a slip. Very short turns ("haan") give weak embeddings, so they join the
closest known voice instead of starting a new customer.
"""

from __future__ import annotations

import itertools
import logging
import threading
from dataclasses import dataclass, field

import numpy as np

from ..config import settings
from .audio import SAMPLE_RATE

OPERATOR = "OPERATOR"
SHORT_TURN_S = 0.9
MAX_RETIRED = 12  # voice prints of settled customers kept to tell returning people apart

log = logging.getLogger("ordersuno.speakers")  # also written to DATA_DIR/speakers.log


class Embedder:
    def __init__(self) -> None:
        import sherpa_onnx

        config = sherpa_onnx.SpeakerEmbeddingExtractorConfig(
            model=str(settings.speaker_model_path), num_threads=settings.embed_threads)
        self._extractor = sherpa_onnx.SpeakerEmbeddingExtractor(config)
        self._lock = threading.Lock()

    def embed(self, samples: np.ndarray) -> np.ndarray:
        with self._lock:
            stream = self._extractor.create_stream()
            stream.accept_waveform(SAMPLE_RATE, samples)
            stream.input_finished()
            vec = np.array(self._extractor.compute(stream), dtype=np.float32)
        return vec / (np.linalg.norm(vec) + 1e-9)


CHANGE_THRESHOLD = 0.45  # single speakers stay above ~0.6 between halves of a turn
_WIN_S, _MIN_PART_S = 1.5, 1.0  # the hop is settings.split_hop_s


def split_by_speaker(samples: np.ndarray, embedder: Embedder, depth: int = 2) -> list[tuple[int, int]]:
    """Cut a turn where the voice changes: "teen chai" + (C2) "ek maggi".

    Two people often answer each other with a gap shorter than the turn pause,
    so the VAD hands us one segment with two voices. Embed sliding 1.5 s
    windows, find the boundary where the voices on either side differ most,
    and cut there if they clearly belong to different people. The cut snaps
    to the quietest 20 ms nearby, which is usually the breath between them.
    """
    n = len(samples)
    if depth == 0 or n < (2 * _MIN_PART_S + 0.5) * SAMPLE_RATE:
        return [(0, n)]
    win, hop = int(_WIN_S * SAMPLE_RATE), int(settings.split_hop_s * SAMPLE_RATE)
    starts = list(range(0, n - win + 1, hop))
    if len(starts) < 4:
        return [(0, n)]
    vecs = np.array([embedder.embed(samples[s:s + win]) for s in starts])

    best_sim, best_k = 1.0, None
    for k in range(2, len(vecs) - 1):
        left, right = vecs[:k].mean(0), vecs[k:].mean(0)
        sim = float(left @ right / (np.linalg.norm(left) * np.linalg.norm(right) + 1e-9))
        if sim < best_sim:
            best_sim, best_k = sim, k
    if best_k is None or best_sim >= CHANGE_THRESHOLD:
        return [(0, n)]

    guess = starts[best_k] + hop  # halfway between the last left and first right window centres
    frame = SAMPLE_RATE // 50
    lo, hi = max(frame, guess - int(0.5 * SAMPLE_RATE)), min(n - frame, guess + int(0.5 * SAMPLE_RATE))
    energies = [(float(np.mean(samples[i:i + frame] ** 2)), i) for i in range(lo, hi, frame)]
    cut = min(energies)[1] if energies else guess
    if cut < _MIN_PART_S * SAMPLE_RATE or n - cut < _MIN_PART_S * SAMPLE_RATE:
        return [(0, n)]

    left = split_by_speaker(samples[:cut], embedder, depth - 1)
    right = split_by_speaker(samples[cut:], embedder, depth - 1)
    return left + [(a + cut, b + cut) for a, b in right]


@dataclass
class Voice:
    key: str  # stable per voice; maps to a customer id once their first words land
    centroid: np.ndarray
    seconds: float
    customer_id: str | None = None
    retired: bool = False  # their order is settled; their next words start a new customer


@dataclass
class Match:
    voice: Voice | None  # None means operator
    similarity: float
    is_new: bool = False
    reason: str = ""  # why, for speakers.log

    @property
    def is_operator(self) -> bool:
        return self.voice is None


@dataclass
class SpeakerRouter:
    operator: np.ndarray | None = None
    voices: list[Voice] = field(default_factory=list)
    _keys: itertools.count = field(default_factory=lambda: itertools.count(1))

    def reset(self, keep_operator: bool = True) -> None:
        self.voices.clear()
        if not keep_operator:
            self.operator = None

    def enroll_operator(self, embedding: np.ndarray) -> None:
        self.operator = embedding

    def assign(self, embedding: np.ndarray, duration_s: float) -> Match:
        """The 7e5c8e3 rules: operator first; a short turn joins the closest
        voice; a longer one joins the closest at SPEAKER_THRESHOLD (0.5) and
        updates its print; otherwise it's someone new. Every decision is
        logged to speakers.log."""
        op_sim = float(embedding @ self.operator) if self.operator is not None else -1.0
        scored = sorted(((float(embedding @ v.centroid), v) for v in self.voices), key=lambda x: -x[0])
        best_sim, best = scored[0] if scored else (-1.0, None)
        second = scored[1][0] if len(scored) > 1 else -1.0
        short = duration_s < SHORT_TURN_S

        def done(match: Match) -> Match:
            who = "operator" if match.is_operator else f"{match.voice.key}/{match.voice.customer_id or '-'}"
            log.info("turn %.1fs -> %s (%s) best=%.2f second=%.2f operator=%.2f voices=%d",
                     duration_s, who, match.reason, best_sim, second, op_sim, len(self.voices))
            return match

        if self.operator is not None and op_sim >= settings.operator_threshold and op_sim >= best_sim:
            return done(Match(None, op_sim, reason="operator"))
        if short:
            # Too short to trust: join the closest voice (operator included).
            if self.operator is not None and op_sim > best_sim and op_sim > 0.2:
                return done(Match(None, op_sim, reason="short, operator closest"))
            if best is not None:
                return done(Match(best, best_sim, reason="short, joined closest"))
        elif best is not None and best_sim >= settings.speaker_threshold:
            self._update(best, embedding, duration_s)
            return done(Match(best, best_sim, reason="joined"))

        voice = Voice(key=f"v{next(self._keys)}", centroid=embedding, seconds=duration_s)
        self.voices.append(voice)
        return done(Match(voice, 1.0, is_new=True, reason="new"))

    def forget(self, voice: Voice) -> None:
        """Drop a brand-new voice that never said anything useful (no ghost slips)."""
        if voice.customer_id is None and not voice.retired:
            self.voices = [v for v in self.voices if v is not voice]

    def retire_customer(self, customer_id: str) -> int:
        """A customer's order is settled: unhook their voice from that customer.

        The voice print stays (embeddings only, in memory) but no longer points
        at a customer, so if this person speaks again they become a new
        customer with a fresh slip. Keeping the print matters: deleting it made
        every round start from one-turn voice prints, which are too weak to
        tell two people apart, so their orders landed on one slip or got lost.
        Only the most recent MAX_RETIRED are kept. Returns how many voices
        were retired (0 for a typed customer, who never had one).
        """
        done = [v for v in self.voices if v.customer_id == customer_id]
        for v in done:
            v.customer_id, v.retired = None, True
        # Most recently settled last, then drop the oldest retired prints.
        self.voices = [v for v in self.voices if v.customer_id != customer_id and not v.retired] \
            + [v for v in self.voices if v.retired and all(v is not d for d in done)] + done
        retired = [v for v in self.voices if v.retired]
        stale = {id(v) for v in retired[:max(0, len(retired) - MAX_RETIRED)]}
        self.voices = [v for v in self.voices if id(v) not in stale]
        return len(done)

    @staticmethod
    def _update(voice: Voice, embedding: np.ndarray, duration_s: float) -> None:
        weight = min(duration_s, 8.0)
        total = min(voice.seconds, 30.0) + weight
        merged = voice.centroid * (min(voice.seconds, 30.0) / total) + embedding * (weight / total)
        voice.centroid = merged / (np.linalg.norm(merged) + 1e-9)
        voice.seconds += duration_s
