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
        return _decode_container(data)
    return pcm16_to_float(data)


def _decode_container(data: bytes) -> np.ndarray:
    """Any container PyAV can open, resampled to 16 kHz mono float32.
    PyAV directly, so the cloud-only build needs no faster-whisper."""
    import av

    chunks: list[np.ndarray] = []
    resampler = av.AudioResampler(format="s16", layout="mono", rate=SAMPLE_RATE)
    with av.open(io.BytesIO(data), mode="r") as container:
        for frame in container.decode(audio=0):
            for out in resampler.resample(frame):
                chunks.append(out.to_ndarray().reshape(-1))
        for out in resampler.resample(None):  # flush what the resampler still holds
            chunks.append(out.to_ndarray().reshape(-1))
    if not chunks:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(chunks).astype(np.float32) / 32768.0
