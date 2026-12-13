"""Read-back voice: Sarvam Bulbul in smart mode.

In basic mode there is no server voice; POST /api/tts answers 503 with a
"key not set" message and the browser speaks the text with speechSynthesis.
"""

from __future__ import annotations

import base64

from .config import settings

# Order.language → Bulbul voice. Bulbul has no Assamese or Urdu voice: the
# nearest one it has reads them. "hinglish" is the old name, kept for clients.
LANGUAGE_CODES = {
    "hindi": "hi-IN", "bengali": "bn-IN", "marathi": "mr-IN", "tamil": "ta-IN", "telugu": "te-IN",
    "kannada": "kn-IN", "malayalam": "ml-IN", "gujarati": "gu-IN", "punjabi": "pa-IN", "odia": "od-IN",
    "assamese": "bn-IN", "urdu": "hi-IN", "english": "en-IN", "hinglish": "hi-IN",
}
LANGUAGE_CODES.update({code: code for code in set(LANGUAGE_CODES.values())})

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
