"""Read-back voice: Sarvam Bulbul in smart mode.

In basic mode there is no server voice; POST /api/tts answers 503 with a
"key not set" message and the browser speaks the text with speechSynthesis.
"""

from __future__ import annotations

import base64

from .config import settings

LANGUAGE_CODES = {"hinglish": "hi-IN", "hindi": "hi-IN", "hi-IN": "hi-IN", "bengali": "bn-IN", "bn-IN": "bn-IN",
                  "english": "en-IN", "en-IN": "en-IN"}

_client = None
_client_key = ""


async def synthesize(text: str, language: str) -> bytes:
    """MP3 bytes of `text` spoken by Bulbul."""
    global _client, _client_key
    if _client is None or _client_key != settings.sarvam_api_key:
        from sarvamai import AsyncSarvamAI

        _client = AsyncSarvamAI(api_subscription_key=settings.sarvam_api_key)
        _client_key = settings.sarvam_api_key

    kwargs = {
        "text": text[:1500],
        "language_code": LANGUAGE_CODES.get(language, "hi-IN"),
        "model": settings.sarvam_tts_model,
        "output_audio_codec": "mp3",
    }
    if settings.sarvam_tts_speaker:
        kwargs["speaker"] = settings.sarvam_tts_speaker
    response = await _client.text_to_speech.convert(**kwargs)
    return b"".join(base64.b64decode(chunk) for chunk in response.audios)
