"""Streaming speech detection and turn segmenting (plan 3.3 steps 2 and 5).

Silero VAD (ONNX, via sherpa-onnx) splits the stream into speech segments.
A segment closes after TURN_PAUSE_S of silence or TURN_MAX_S of continuous
speech; each closed segment is one speaker turn. The same pass measures the
noise floor for the "too noisy" banner.
"""

from __future__ import annotations

import time
from dataclasses import dataclass

import numpy as np

from ..config import settings
from .audio import SAMPLE_RATE, dbfs


@dataclass
class Segment:
    samples: np.ndarray
    start_s: float  # seconds since the stream started
    vad_ms: int  # time spent in the VAD while this segment was being heard

    @property
    def duration_s(self) -> float:
        return len(self.samples) / SAMPLE_RATE


class NoiseMeter:
    """noise.high after NOISE_HOLD_S of loud non-speech; noise.ok after 1.5 s of quiet."""

    def __init__(self) -> None:
        self.high = False
        self._loud_since: float | None = None
        self._quiet_since: float | None = None

    def update(self, level_dbfs: float, speech: bool, now: float) -> str | None:
        loud = level_dbfs > settings.noise_dbfs
        if loud and not speech:
            self._quiet_since = None
            self._loud_since = self._loud_since or now
            if not self.high and now - self._loud_since >= settings.noise_hold_s:
                self.high = True
                return "noise.high"
        else:
            self._loud_since = None
            if level_dbfs < settings.noise_dbfs - 3:
                self._quiet_since = self._quiet_since or now
                if self.high and now - self._quiet_since >= 1.5:
                    self.high = False
                    return "noise.ok"
        return None


class StreamingVad:
    def __init__(self) -> None:
        import sherpa_onnx

        config = sherpa_onnx.VadModelConfig(
            silero_vad=sherpa_onnx.SileroVadModelConfig(
                model=str(settings.vad_model_path),
                threshold=settings.vad_threshold,
                min_silence_duration=settings.turn_pause_s,
                min_speech_duration=0.25,
                max_speech_duration=settings.turn_max_s,
            ),
            sample_rate=SAMPLE_RATE,
        )
        self._vad = sherpa_onnx.VoiceActivityDetector(config, buffer_size_in_seconds=30)
        self._spent_ms = 0.0

    def accept(self, samples: np.ndarray) -> tuple[list[Segment], bool, float]:
        """Feed one frame. Returns (closed segments, speech now?, frame level in dBFS)."""
        t0 = time.perf_counter()
        self._vad.accept_waveform(samples)
        speech = self._vad.is_speech_detected()
        segments = self._drain()
        self._spent_ms += (time.perf_counter() - t0) * 1000
        return segments, speech, dbfs(samples)

    def flush(self) -> list[Segment]:
        self._vad.flush()
        return self._drain()

    def reset(self) -> None:
        self._vad.reset()
        self._spent_ms = 0.0

    def _drain(self) -> list[Segment]:
        out = []
        while not self._vad.empty():
            seg = self._vad.front
            out.append(Segment(np.array(seg.samples, dtype=np.float32), seg.start / SAMPLE_RATE,
                               int(self._spent_ms)))
            self._vad.pop()
            self._spent_ms = 0.0
        return out
