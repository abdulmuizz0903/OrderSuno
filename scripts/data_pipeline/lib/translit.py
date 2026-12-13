"""Indic script → colloquial lowercase Roman, as Saaras `translit` mode writes it.

Not academic transliteration: no diacritics, schwa dropped at word ends,
and a light random spread of common spellings (chai / chay, aa / a,
ee / i, oo / u, w / v) so the model does not lock onto one spelling.

The nine Brahmic blocks (Devanagari, Bengali, Gurmukhi, Gujarati, Odia,
Tamil, Telugu, Kannada, Malayalam) share one ISCII-derived layout: a letter
sits at the same offset in every block. So one table, keyed by offset,
covers them all; a few script-specific letters are added. Urdu (Arabic
script) has its own consonant map.
"""

from __future__ import annotations

import random
import re
import unicodedata

_BLOCKS = [0x0900, 0x0980, 0x0A00, 0x0A80, 0x0B00, 0x0B80, 0x0C00, 0x0C80, 0x0D00]

# Offsets within a block.
_VOWELS = {0x05: "a", 0x06: "aa", 0x07: "i", 0x08: "ee", 0x09: "u", 0x0A: "oo", 0x0B: "ri", 0x0C: "li",
           0x0D: "e", 0x0E: "e", 0x0F: "e", 0x10: "ai", 0x11: "o", 0x12: "o", 0x13: "o", 0x14: "au"}
_CONS = {0x15: "k", 0x16: "kh", 0x17: "g", 0x18: "gh", 0x19: "n", 0x1A: "ch", 0x1B: "chh", 0x1C: "j", 0x1D: "jh",
         0x1E: "n", 0x1F: "t", 0x20: "th", 0x21: "d", 0x22: "dh", 0x23: "n", 0x24: "t", 0x25: "th", 0x26: "d",
         0x27: "dh", 0x28: "n", 0x29: "n", 0x2A: "p", 0x2B: "ph", 0x2C: "b", 0x2D: "bh", 0x2E: "m", 0x2F: "y",
         0x30: "r", 0x31: "r", 0x32: "l", 0x33: "l", 0x34: "zh", 0x35: "v", 0x36: "sh", 0x37: "sh", 0x38: "s",
         0x39: "h", 0x58: "q", 0x59: "kh", 0x5A: "g", 0x5B: "z", 0x5C: "r", 0x5D: "rh", 0x5E: "f", 0x5F: "y",
         0x71: "w"}
_MATRAS = {0x3E: "aa", 0x3F: "i", 0x40: "ee", 0x41: "u", 0x42: "oo", 0x43: "ri", 0x45: "e", 0x46: "e", 0x47: "e",
           0x48: "ai", 0x49: "o", 0x4A: "o", 0x4B: "o", 0x4C: "au", 0x57: "au", 0x62: "li"}
_VIRAMA = 0x4D
_NUKTA = 0x3C
_SIGNS = {0x01: "n", 0x02: "n", 0x03: "h", 0x70: "n"}  # candrabindu, anusvara, visarga, Gurmukhi tippi
_ADDAK = 0x0A71  # Gurmukhi: doubles the next consonant
_MALAYALAM_CHILLU = {0x0D7A: "n", 0x0D7B: "n", 0x0D7C: "r", 0x0D7D: "l", 0x0D7E: "l", 0x0D7F: "k", 0x0D54: "m"}
# Odia "ଯ" (offset 0x2F) sounds like "j"; Bengali "য" too.
_JA_AS_YA = {0x09AF, 0x0B2F}

_URDU = {"ا": "a", "آ": "aa", "ب": "b", "پ": "p", "ت": "t", "ٹ": "t", "ث": "s", "ج": "j", "چ": "ch", "ح": "h",
         "خ": "kh", "د": "d", "ڈ": "d", "ذ": "z", "ر": "r", "ڑ": "r", "ز": "z", "ژ": "zh", "س": "s", "ش": "sh",
         "ص": "s", "ض": "z", "ط": "t", "ظ": "z", "ع": "", "غ": "gh", "ف": "f", "ق": "q", "ک": "k", "ك": "k",
         "گ": "g", "ل": "l", "م": "m", "ن": "n", "ں": "n", "و": "o", "ہ": "h", "ه": "h", "ھ": "h", "ء": "",
         "ی": "i", "ي": "i", "ے": "e", "ۓ": "e", "ئ": "i", "ؤ": "o", "ة": "a", "ۃ": "a",
         "َ": "a", "ِ": "i", "ُ": "u", "ً": "", "ّ": "", "ْ": "", "۔": ".", "،": ",", "؟": "?"}


def _block(ch: str) -> int | None:
    code = ord(ch)
    for start in _BLOCKS:
        if start <= code < start + 0x80:
            return start
    return None


def _digit(ch: str) -> str | None:
    code = ord(ch)
    for start in [*_BLOCKS, 0x0660, 0x06F0]:
        zero = start + 0x66 if start in _BLOCKS else start
        if zero <= code <= zero + 9:
            return str(code - zero)
    return None


_SCHWA_DROPPING = {0x0900, 0x0980, 0x0A00, 0x0A80}  # Indo-Aryan blocks; Dravidian and Odia keep the "a"
_VOWEL_END = tuple("aeiou")


def _brahmic_word(word: str) -> str:
    out: list[str] = []
    pending_a = False  # a consonant is waiting for its inherent vowel
    pending_drop = False  # ...and that vowel would be dropped before a consonant + vowel sign (Hindi "ekta")
    double_next = False
    chars = list(unicodedata.normalize("NFC", word))
    first_block = next((_block(c) for c in chars if _block(c) is not None), None)
    drops = first_block in _SCHWA_DROPPING
    i = 0
    while i < len(chars):
        ch = chars[i]
        code = ord(ch)
        start = _block(ch)
        d = _digit(ch)
        if d is not None:
            if pending_a:
                out.append("a")
                pending_a = False
            out.append(d)
        elif code in _MALAYALAM_CHILLU:
            if pending_a:
                out.append("a")
            out.append(_MALAYALAM_CHILLU[code])
            pending_a = False
        elif code == _ADDAK:
            double_next = True
        elif start is None:
            if pending_a:
                out.append("a")
                pending_a = False
            out.append(ch)
        else:
            off = code - start
            nxt = ord(chars[i + 1]) - start if i + 1 < len(chars) and _block(chars[i + 1]) == start else None
            if start == 0x0980 and off in (0x70, 0x71):  # Assamese ৰ, ৱ
                if pending_a:
                    out.append("a")
                out.append("r" if off == 0x70 else "w")
                pending_a = False
            elif off in _CONS:
                after = i + 2 if nxt == _NUKTA else i + 1
                has_matra = after < len(chars) and _block(chars[after]) == start and \
                    ord(chars[after]) - start in _MATRAS
                if pending_a and not (pending_drop and has_matra):
                    out.append("a")
                cons = "j" if code in _JA_AS_YA else _CONS[off]
                if nxt == _NUKTA:
                    cons = "y" if code in _JA_AS_YA else \
                        {"k": "q", "kh": "kh", "g": "g", "j": "z", "ph": "f", "d": "r", "dh": "rh"}.get(cons, cons)
                    i += 1
                pending_drop = drops and bool(out) and "".join(out).endswith(_VOWEL_END)
                if double_next:
                    cons = cons[0] + cons
                    double_next = False
                out.append(cons)
                pending_a = True
            elif off in _MATRAS:
                out.append(_MATRAS[off])
                pending_a = False
            elif off == _VIRAMA:
                pending_a = False
                if start == 0x0D00 and i == len(chars) - 1:
                    out.append("u")  # Malayalam word-final virama is spoken "u": onnu, vendu
            elif off in _VOWELS:
                if pending_a:
                    out.append("a")
                out.append(_VOWELS[off])
                pending_a = False
            elif off in _SIGNS and (off != 0x70 or start == 0x0A00):
                if pending_a:
                    out.append("a")
                    pending_a = False
                out.append(_SIGNS[off])
            elif off == _NUKTA:
                pass
            else:  # dandas and rarer signs
                if pending_a:
                    out.append("a")
                    pending_a = False
                out.append("." if off in (0x64, 0x65) else "")
        i += 1
    if pending_a and not drops:
        out.append("a")  # Dravidian and Odia keep the final vowel: "anna", "beda"
    return "".join(out)


def _urdu_word(word: str) -> str:
    out = []
    for i, ch in enumerate(word):
        d = _digit(ch)
        if d is not None:
            out.append(d)
            continue
        r = _URDU.get(ch, ch)
        if ch == "و" and i == 0:
            r = "v"
        if ch in "یي" and i == 0:
            r = "y"
        if ch == "ا" and i > 0:
            r = "aa"
        out.append(r)
    return "".join(out)  # Urdu leaves short vowels unwritten; ASR Roman output often does too


def _is_urdu(word: str) -> bool:
    return any(0x0600 <= ord(c) <= 0x06FF for c in word)


def _spread(word: str, rng: random.Random) -> str:
    """A common alternative spelling, sometimes."""
    if rng.random() < 0.5:
        word = word.replace("aa", "a") if rng.random() < 0.6 else word
        word = word.replace("ee", "i") if rng.random() < 0.6 else word
        word = word.replace("oo", "u") if rng.random() < 0.5 else word
        word = re.sub(r"^v", "w", word) if rng.random() < 0.3 else word
        word = word.replace("chh", "ch") if rng.random() < 0.5 else word
        word = re.sub(r"aay$", "ai", word) if rng.random() < 0.7 else word
    return word


class Transliterator:
    """One instance per sample: the same native word gets the same spelling throughout."""

    def __init__(self, seed: int, spread: bool = True) -> None:
        self.rng = random.Random(seed)
        self.spread = spread
        self.words: dict[str, str] = {}

    def word(self, word: str) -> str:
        if word not in self.words:
            if _is_urdu(word):
                roman = _urdu_word(word)
            elif any(_block(c) is not None for c in word):
                roman = _brahmic_word(word)
            else:
                roman = word
            if roman != word:
                roman = _spread(roman.lower(), self.rng) if self.spread else roman.lower()
            self.words[word] = roman
        return self.words[word]

    def text(self, text: str) -> str:
        parts = re.split(r"(\s+|[,.!?।॥۔،؟])", text)
        return "".join(self.word(p) if p and not p.isspace() else p for p in parts).replace("।", ".")
