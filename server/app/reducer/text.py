"""Turn any transcript into comparable Roman tokens.

Transcripts arrive in three shapes: Roman Hinglish ("do chai"), Devanagari
(Sarvam codemix, Whisper in Hindi) and Bengali script. We transliterate the
Indic scripts to rough Roman, then apply one "sound key" to both the
transcript and the menu aliases, so "चीनी", "cheeni" and "chini" all become
"chini" and compare equal.
"""

from __future__ import annotations

import re
import unicodedata

# Devanagari, by code point. Bengali (U+0980 block) shares this layout, so
# a Bengali letter maps through its Devanagari twin at offset -0x80.
_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "f", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh", "ष": "sh", "स": "s", "ह": "h",
    "ड़": "r", "ढ़": "rh", "क़": "k", "ख़": "kh", "ग़": "g", "ज़": "z", "फ़": "f", "य़": "y",
}
_VOWELS = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ऋ": "ri",
    "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au", "ऑ": "o", "ऍ": "e",
}
_MATRAS = {
    "ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "au", "ॉ": "o", "ॅ": "e",
}
_VIRAMA = "्"
_NASAL = {"ं": "n", "ँ": "n", "ः": "h"}
_NUKTA = "़"
_DIGITS = {chr(0x0966 + i): str(i) for i in range(10)} | {chr(0x09E6 + i): str(i) for i in range(10)}


def _bengali_to_devanagari(ch: str) -> str:
    code = ord(ch)
    if 0x0980 <= code <= 0x09FF and code not in range(0x09E6, 0x09F0):
        if ch == "য":  # Bengali "ya" sounds like "j"
            return "ज"
        return chr(code - 0x80)
    return ch


def transliterate(text: str) -> str:
    """Rough Indic-to-Roman: good enough to match menu words, not for display."""
    text = unicodedata.normalize("NFC", "".join(_bengali_to_devanagari(c) for c in text))
    out: list[str] = []
    i = 0
    while i < len(text):
        ch = text[i]
        nxt = text[i + 1] if i + 1 < len(text) else ""
        if nxt == _NUKTA and ch + _NUKTA in _CONSONANTS:
            ch, i = ch + _NUKTA, i + 1
            nxt = text[i + 1] if i + 1 < len(text) else ""
        if ch in _CONSONANTS:
            out.append(_CONSONANTS[ch])
            if nxt == _VIRAMA:
                i += 1
            elif nxt in _MATRAS:
                out.append(_MATRAS[nxt])
                i += 1
            else:
                # Inherent "a", dropped at the end of a word (Hindi schwa deletion).
                after = text[i + 1] if i + 1 < len(text) else ""
                # The danda "।", "॥" and Indic digits sit in the Devanagari block but
                # end a word: "बगैर।" is "bagair", not "bagaira" (which hid "cheeni
                # ke bagair" and turned "without sugar" into 1 kg of Sugar).
                word_ends = not after or not ("ऀ" <= after <= "ॿ") or after in "।॥" or after in _DIGITS
                if not word_ends:
                    out.append("a")
        elif ch in _VOWELS:
            out.append(_VOWELS[ch])
        elif ch in _MATRAS:
            out.append(_MATRAS[ch])
        elif ch in _NASAL:
            out.append(_NASAL[ch])
        elif ch in _DIGITS:
            out.append(_DIGITS[ch])
        elif ch in ("।", "॥"):
            out.append(".")
        elif ch == _VIRAMA:
            pass
        else:
            out.append(ch)
        i += 1
    return "".join(out)


_SOUND_RULES = [
    (re.compile(r"ph"), "f"),
    (re.compile(r"sh"), "s"),
    (re.compile(r"c(?!h)"), "k"),
    (re.compile(r"q"), "k"),
    (re.compile(r"x"), "ks"),
    (re.compile(r"w"), "v"),
    (re.compile(r"z"), "j"),
    (re.compile(r"ee|ea"), "i"),
    (re.compile(r"oo"), "u"),
    (re.compile(r"(.)\1+"), r"\1"),  # collapse doubles: aa→a, ff→f
    (re.compile(r"y$"), "i"),        # chay → chai, maggy → maggi
]


def sound_key(word: str) -> str:
    """One spelling per sound, so variant spellings compare equal."""
    key = word.lower()
    for pattern, repl in _SOUND_RULES:
        key = pattern.sub(repl, key)
    return key


def normalize(text: str) -> str:
    """Transliterate, lowercase, keep clause punctuation as separate tokens."""
    text = transliterate(text).lower()
    text = text.replace("-", " ").replace("’", "'")
    text = re.sub(r"[,;.!?]+", " , ", text)
    text = re.sub(r"[^a-z0-9., ']+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def tokens(text: str) -> list[str]:
    """Sound-keyed tokens; "," marks a clause break."""
    return [t if t == "," else sound_key(t) for t in normalize(text).split()]
