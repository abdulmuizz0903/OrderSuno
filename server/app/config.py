"""Settings from environment variables, and the basic/smart mode switch.

Every variable is optional: with none set, the app runs in basic mode on
local models only. Smart mode swaps in cloud providers for each part whose
key is present; a part whose key is missing reports "key not set" and keeps
using its basic implementation, so the counter never stops working.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

SERVER_DIR = Path(__file__).resolve().parent.parent


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _key(name: str) -> str:
    """A secret, or "" when unset or still the .env.example placeholder."""
    value = _env(name)
    return "" if value.lower().startswith("your-") else value


def _env_float(name: str, default: float) -> float:
    try:
        return float(_env(name) or default)
    except ValueError:
        return default


def _env_bool(name: str, default: bool) -> bool:
    value = _env(name).lower()
    if not value:
        return default
    return value in {"1", "true", "yes", "on"}


@dataclass
class Settings:
    # Keys (smart mode). Never sent to the browser; only "set / not set" is.
    sarvam_api_key: str = _key("SARVAM_API_KEY")
    gemini_api_key: str = _key("GEMINI_API_KEY")

    # Start in smart mode? The operator can flip it at runtime (PUT /api/settings).
    smart_mode: bool = _env_bool("SMART_MODE", False)

    # Hosted build (the render branch): no local Whisper installed, smart mode
    # always on. Speech-to-text needs SARVAM_API_KEY; the order reader still
    # falls back to the rule-based reducer, which is plain code, not a model.
    cloud_only: bool = _env_bool("CLOUD_ONLY", False)
    # Public link: every browser gets its own counter (slips, menu, UPI, voice),
    # kept in memory. Off for a shop's own install, where one counter is right.
    multi_counter: bool = _env_bool("MULTI_COUNTER", False)
    max_counters: int = int(_env("MAX_COUNTERS") or 200)
    # The built frontend, when one server serves both (the render branch's image).
    static_dir: Path | None = Path(_env("STATIC_DIR")) if _env("STATIC_DIR") else None

    # Smart reducer. A fast model: at a counter, speed beats size.
    # Flash-Lite: correct on the fixtures at ~1.3 s a turn. Any model from ListModels works here.
    gemini_model: str = _env("GEMINI_MODEL", "gemini-3.5-flash-lite")
    llm_timeout_s: float = _env_float("LLM_TIMEOUT_S", 4.0)

    # Basic transcription: local Whisper through faster-whisper (CTranslate2).
    whisper_model: str = _env("WHISPER_MODEL", "small")
    whisper_device: str = _env("WHISPER_DEVICE", "cpu")
    whisper_compute_type: str = _env("WHISPER_COMPUTE_TYPE", "int8")
    # "en" gives Roman-script Hinglish, which the rule reducer reads best.
    whisper_language: str = _env("WHISPER_LANGUAGE", "en")

    # Smart transcription and read-back voice.
    sarvam_asr_model: str = _env("SARVAM_ASR_MODEL", "saaras:v4")
    sarvam_asr_mode: str = _env("SARVAM_ASR_MODE", "codemix")
    sarvam_tts_model: str = _env("SARVAM_TTS_MODEL", "bulbul:v3")
    sarvam_tts_speaker: str = _env("SARVAM_TTS_SPEAKER", "")

    # Audio pipeline tuning.
    turn_pause_s: float = _env_float("TURN_PAUSE_S", 0.6)
    turn_max_s: float = _env_float("TURN_MAX_S", 8.0)
    vad_threshold: float = _env_float("VAD_THRESHOLD", 0.5)
    speaker_threshold: float = _env_float("SPEAKER_THRESHOLD", 0.5)
    operator_threshold: float = _env_float("OPERATOR_THRESHOLD", 0.55)
    noise_dbfs: float = _env_float("NOISE_DBFS", -32.0)
    noise_hold_s: float = _env_float("NOISE_HOLD_S", 10.0)
    stale_after_s: float = _env_float("STALE_AFTER_S", 120.0)
    review_confidence: float = _env_float("REVIEW_CONFIDENCE", 0.75)
    # CPU knobs. A server with a fraction of a CPU (Render's free plan) runs
    # faster on one thread and with a coarser voice-change scan.
    embed_threads: int = int(_env("EMBED_THREADS") or 2)
    split_hop_s: float = _env_float("SPLIT_HOP_S", 0.5)
    asr_timeout_s: float = _env_float("ASR_TIMEOUT_S", 10.0)

    # Where things live.
    models_dir: Path = Path(_env("MODELS_DIR") or SERVER_DIR / "models")
    data_dir: Path = Path(_env("DATA_DIR") or SERVER_DIR / "data")
    replay_dir: Path = Path(_env("REPLAY_DIR") or SERVER_DIR.parent / "demo" / "replays")

    # UPI details for the bill sheet (shown to the browser).
    # Starting values only; the operator can change them in Setup (saved in DATA_DIR).
    # No UPI ID = the bill shows a demo QR that can't move money.
    upi_vpa: str = _env("UPI_VPA", "")
    shop_name: str = _env("SHOP_NAME", "OrderSuno")

    @property
    def vad_model_path(self) -> Path:
        return self.models_dir / "silero_vad.onnx"

    @property
    def speaker_model_path(self) -> Path:
        return self.models_dir / "speaker.onnx"

    @property
    def whisper_dir(self) -> Path:
        return self.models_dir / "whisper"


settings = Settings()


def component_status() -> dict:
    """What each part of the pipeline is running right now, for the UI.

    `smart` is what smart mode would use; `active` is what actually runs.
    `missing_key` is set when smart mode is on but that part's key is not.
    """
    smart = settings.smart_mode or settings.cloud_only
    local_asr = "Not available in this online demo" if settings.cloud_only else f"Whisper {settings.whisper_model} (local)"
    parts = {
        "transcription": ("SARVAM_API_KEY", settings.sarvam_api_key,
                          f"Sarvam {settings.sarvam_asr_model}", local_asr),
        "reducer": ("GEMINI_API_KEY", settings.gemini_api_key,
                    f"Gemini {settings.gemini_model}", "Rule-based (local)"),
        "read_back": ("SARVAM_API_KEY", settings.sarvam_api_key,
                      f"Sarvam {settings.sarvam_tts_model}", "Browser voice"),
    }
    out: dict[str, dict] = {}
    for name, (key_name, key, smart_label, basic_label) in parts.items():
        use_smart = smart and bool(key)
        out[name] = {
            "active": smart_label if use_smart else basic_label,
            "smart": use_smart,
            "key": key_name,
            "key_set": bool(key),
            "missing_key": key_name if smart and not key else None,
        }
    # Diarization has no cloud tier: the local ONNX stack is the same model
    # family diart uses (pyannote-style embeddings), with no token needed.
    out["diarization"] = {
        "active": "Silero VAD + CAM++ voice embeddings (local)",
        "smart": False, "key": None, "key_set": True, "missing_key": None,
    }
    return out


def missing_keys() -> list[str]:
    seen: list[str] = []
    for part in component_status().values():
        key = part["missing_key"]
        if key and key not in seen:
            seen.append(key)
    return seen


def smart_on() -> bool:
    return settings.smart_mode or settings.cloud_only


def use_smart_asr() -> bool:
    return smart_on() and bool(settings.sarvam_api_key)


def use_smart_reducer() -> bool:
    return smart_on() and bool(settings.gemini_api_key)


def use_smart_tts() -> bool:
    return smart_on() and bool(settings.sarvam_api_key)
