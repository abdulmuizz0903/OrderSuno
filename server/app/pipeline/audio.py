"""PCM helpers. The wire format is PCM16, 16 kHz, mono (contract)."""

from __future__ import annotations

import io
import wave

import numpy as np

SAMPLE_RATE = 16000


def pcm16_to_float(data: bytes) -> np.ndarray:
    usable = len(data) - (len(data) % 2)
    return np.frombuffer(data[:usable], dtype="<i2").astype(np.float32) / 32768.0


def float_to_wav(samples: np.ndarray, rate: int = SAMPLE_RATE) -> bytes:
    pcm = (np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes()
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(pcm)
    return buf.getvalue()


def dbfs(samples: np.ndarray) -> float:
    rms = float(np.sqrt(np.mean(np.square(samples)))) if len(samples) else 0.0
    return 20 * np.log10(max(rms, 1e-6))


def decode_any(data: bytes) -> np.ndarray:
    """Any upload (wav, webm/opus, mp3, raw PCM16) → float32 16 kHz mono."""
    if data[:4] == b"RIFF" or data[:4] == b"\x1aE\xdf\xa3" or data[:3] == b"ID3" or data[:4] == b"OggS" \
            or data[4:8] == b"ftyp" or data[:2] == b"\xff\xfb":
        from faster_whisper.audio import decode_audio  # PyAV under the hood

        return decode_audio(io.BytesIO(data), sampling_rate=SAMPLE_RATE)
    return pcm16_to_float(data)
