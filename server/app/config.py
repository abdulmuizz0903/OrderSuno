"""Settings from environment variables, and which part of the pipeline runs where.

Every variable is optional. Each cloud part is used whenever its key is set
(Gemini reads orders, Sarvam hears and speaks); a part without its key runs
on its local fallback, so the counter never stops working. There is no
on/off switch: the rule reducer is only the fallback for when Gemini is
slow, over its limit, or failing (see Counter.apply_utterance).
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



@dataclass
class Settings:
    # Keys (smart mode). Never sent to the browser; only "set / not set" is.
    sarvam_api_key: str = _key("SARVAM_API_KEY")
    gemini_api_key: str = _key("GEMINI_API_KEY")

    # The online preview (the render branch). CLOUD_ONLY: no local Whisper
    # installed, so speech needs SARVAM_API_KEY (the order reader still falls
    # back to the rules). MULTI_COUNTER: every browser gets its own counter,
    # menu, UPI, voice and records, in memory, and no login is asked for.
    # Both off for a shop's own install.
    cloud_only: bool = os.environ.get("CLOUD_ONLY", "").strip().lower() in {"1", "true", "yes", "on"}
    multi_counter: bool = os.environ.get("MULTI_COUNTER", "").strip().lower() in {"1", "true", "yes", "on"}
    max_counters: int = int(_env("MAX_COUNTERS") or 200)
    # Where the preview tells visitors to get the full app.
    repo_url: str = _env("REPO_URL", "https://github.com/abdulmuizz0903/OrderSuno")

    # CPU knobs. A server with a fraction of a CPU (Render's free plan) runs
    # faster on one thread and with a coarser voice-change scan.
    embed_threads: int = int(_env("EMBED_THREADS") or 2)
    split_hop_s: float = _env_float("SPLIT_HOP_S", 0.5)
    asr_timeout_s: float = _env_float("ASR_TIMEOUT_S", 10.0)

    # Smart reducer. A fast model: at a counter, speed beats size.
    # Flash-Lite: correct on the fixtures at ~1.3 s a turn. Any model from ListModels works here.
    gemini_model: str = _env("GEMINI_MODEL", "gemini-3.5-flash-lite")
    llm_timeout_s: float = _env_float("LLM_TIMEOUT_S", 4.0)

    # Which model reads orders in smart mode: "gemini" (cloud) or "local", any
    # OpenAI-compatible server (vLLM on this Mac or a GPU box) running Gemma 4
    # E2B, base or fine-tuned. The fine-tune is a LoRA served under its own
    # model name, so switching is LOCAL_LLM_MODEL only. See docs/LOCAL_LLM.md.
    reducer_backend: str = _env("REDUCER_BACKEND", "gemini").lower()
    local_llm_base_url: str = _env("LOCAL_LLM_BASE_URL", "http://localhost:8001/v1")
    local_llm_model: str = _env("LOCAL_LLM_MODEL", "gemma-4-e2b")
    local_llm_api_key: str = _key("LOCAL_LLM_API_KEY")
    # A local model on a laptop is slower than Gemini; give it its own budget.
    local_llm_timeout_s: float = _env_float("LOCAL_LLM_TIMEOUT_S", 8.0)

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
    # Calibrated on a real counter recording replayed under phone-speaker,
    # room-echo, noise and cut-short damage: the same person scored 0.34-0.80,
    # and different people at most 0.27 live. 0.30 plus a closeness margin
    # (speakers.MARGIN) made no wrong decision in any of 16 damaged versions;
    # 0.50 made six. See scripts/voices.py to check a new recording.
    speaker_threshold: float = _env_float("SPEAKER_THRESHOLD", 0.30)
    operator_threshold: float = _env_float("OPERATOR_THRESHOLD", 0.55)
    noise_dbfs: float = _env_float("NOISE_DBFS", -32.0)
    noise_hold_s: float = _env_float("NOISE_HOLD_S", 10.0)
    stale_after_s: float = _env_float("STALE_AFTER_S", 120.0)
    review_confidence: float = _env_float("REVIEW_CONFIDENCE", 0.75)

    # Where things live.
    models_dir: Path = Path(_env("MODELS_DIR") or SERVER_DIR / "models")
    data_dir: Path = Path(_env("DATA_DIR") or SERVER_DIR / "data")
    replay_dir: Path = Path(_env("REPLAY_DIR") or SERVER_DIR.parent / "demo" / "replays")
    # The built frontend (npm run build). The server hands it out itself, so the
    # whole app is one process on one port. run.py builds it before starting.
    static_dir: Path = Path(_env("STATIC_DIR") or SERVER_DIR.parent / "web" / "dist")

    # UPI details for the bill sheet (shown to the browser).
    # Starting values only; the operator can change them in Setup (saved in DATA_DIR).
    # No UPI ID = the bill shows a demo QR that can't move money.
    # The first owner account, made on first start if there are no accounts yet.
    # Optional: without them the app asks for an owner on the login screen.
    owner_username: str = _env("OWNER_USERNAME", "")
    owner_password: str = _key("OWNER_PASSWORD")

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

    `smart` is whether the cloud part runs; `active` is what actually runs.
    `missing_key` names the key to set for the cloud part, when it is missing.
    """
    smart = True
    parts = {
        "transcription": ("SARVAM_API_KEY", settings.sarvam_api_key,
                          f"Sarvam {settings.sarvam_asr_model}",
                          "Not available in the online preview" if settings.cloud_only
                          else f"Whisper {settings.whisper_model} (local)"),
        "reducer": ("GEMINI_API_KEY", settings.gemini_api_key,
                    f"Gemini {settings.gemini_model}", "Rule-based (local)")
        if not use_local_reducer() else
        ("LOCAL_LLM_BASE_URL", settings.local_llm_base_url,
         f"{settings.local_llm_model} (local server)", "Rule-based (local)"),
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


def use_smart_asr() -> bool:
    return bool(settings.sarvam_api_key)


def use_local_reducer() -> bool:
    """The reducer talks to a local OpenAI-compatible server instead of Gemini."""
    return settings.reducer_backend == "local"


def use_smart_reducer() -> bool:
    if use_local_reducer():
        return bool(settings.local_llm_base_url)
    return bool(settings.gemini_api_key)


def reducer_timeout_s() -> float:
    return settings.local_llm_timeout_s if use_local_reducer() else settings.llm_timeout_s


def reducer_label() -> dict:
    """What reads orders right now, in a few words for the top bar."""
    if not use_smart_reducer():
        return {"backend": "rules", "label": "Rules"}
    if use_local_reducer():
        model = settings.local_llm_model
        return {"backend": "local", "label": "Gemma (local)" if "gemma" in model.lower() else f"{model} (local)"}
    return {"backend": "gemini", "label": "Gemini"}


def use_smart_tts() -> bool:
    return bool(settings.sarvam_api_key)
