"""Basic-mode order reducer: Hinglish counter speech to order lines, no LLM.

Same contract as the smart reducer: current lines + one new utterance +
recent operator lines in, the full updated line list out. The rules:

- The latest quantity wins ("nahi nahi, teen chai kar do" sets chai to 3).
- "ek aur chai" / "one more chai" adds instead.
- "cancel", "rehne do", "nahi chahiye", "hatao" remove the referenced item.
- "<n> mein <modifier>" and "<fewer than all> <item> <modifier>" become
  per-unit modifiers ("teen chai, ek mein cheeni kam").
- A "haan" right after an operator question edits the item that question was about.
- Never invent items: a word we can't place becomes a flagged line, not a guess.
"""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher

from ..models import Menu, MenuItem, OperatorLine, OrderLine, PerUnitModifier
from .ids import first_free_line_id
from .text import normalize, sound_key, tokens

# ---------------------------------------------------------------- vocabulary

_NUMBER_WORDS = {
    # Hindi / Hinglish
    "ek": 1, "do": 2, "teen": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5,
    "chhe": 6, "chhah": 6, "che": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10,
    "gyarah": 11, "barah": 12, "bees": 20,
    "aadha": 0.5, "adha": 0.5, "aadhi": 0.5, "dedh": 1.5, "derh": 1.5, "dhai": 2.5, "arhai": 2.5,
    "pav": 0.25, "paav": 0.25, "sawa": 1.25,
    # Bengali
    "dui": 2, "tin": 3, "chhoy": 6, "aat": 8, "noy": 9, "dosh": 10,
    # English
    "a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
    "seven": 7, "eight": 8, "nine": 9, "ten": 10, "half": 0.5, "quarter": 0.25,
    "single": 1, "double": 2,
}
NUMBERS: dict[str, float] = {sound_key(w): v for w, v in _NUMBER_WORDS.items()}
_WEAK_NUMBERS = {sound_key(w) for w in ("a", "an", "do", "single", "double")}  # only right before an item

_UNIT_WORDS = {
    "kg": "kg", "kilo": "kg", "kilos": "kg", "kilogram": "kg",
    "gram": "gram", "grams": "gram", "gm": "gram", "gms": "gram", "g": "gram",
    "plate": None, "plates": None, "cup": None, "cups": None, "glass": None,
    "packet": None, "packets": None, "piece": None, "pieces": None, "pc": None, "pcs": None,
    "bottle": None, "bottles": None,
}
UNITS = {sound_key(w): u for w, u in _UNIT_WORDS.items()}

# Canonical modifier → ways people say it. Longest phrases match first.
MODIFIER_SYNONYMS: dict[str, list[str]] = {
    "bina cheeni": ["bina cheeni", "cheeni ke bina", "cheeni ke bagair", "bagair cheeni", "without sugar",
                    "no sugar", "sugar free", "sugarless", "cheeni nahi", "cheeni ke bagar", "cheeni ke begar",
                    "bagar cheeni", "cheeni bina", "chini chara", "चीनी के बिना", "चीनी के बगैर"],
    "cheeni kam": ["cheeni kam", "kam cheeni", "less sugar", "low sugar", "kam meetha", "halka meetha"],
    "extra cheeni": ["extra cheeni", "zyada cheeni", "jyada cheeni", "extra sugar", "more sugar"],
    "kam spicy": ["kam spicy", "less spicy", "kam teekha", "kam tikha", "mild", "not spicy", "halka spicy"],
    "spicy": ["spicy", "teekha", "tikha", "masaledar", "jhal"],
    "extra cheese": ["extra cheese", "cheese extra", "zyada cheese", "double cheese", "more cheese"],
    "cheese": ["cheese"],
    "double masala": ["double masala", "extra masala", "zyada masala"],
    "kadak": ["kadak", "karak", "strong"],
    "cutting": ["cutting", "half cup"],
    "adrak": ["adrak", "ginger"],
    "elaichi": ["elaichi", "ilaichi", "cardamom"],
    "extra butter": ["extra butter", "zyada butter", "extra makhan"],
    "extra maska": ["extra maska", "zyada maska"],
    "chilled": ["chilled", "thanda wala", "cold wala"],
    "egg": ["egg", "anda", "ande wala"],
    "garam": ["garam", "hot", "gorom"],
}

_CANCEL_PHRASES = ["cancel", "cancel karo", "rehne do", "rahne do", "nahi chahiye", "nai chahiye", "nahin chahiye",
                   "mat do", "mat dena", "hatao", "hata do", "hata dijiye", "remove", "dont want", "don't want",
                   "no need", "nako", "lagbe na", "lagbena", "chhodo", "chhod do"]
_CANCEL_ALL = ["sab cancel", "sab kuch cancel", "poora cancel", "pura cancel", "order cancel",
               "kuch nahi chahiye", "kuchh nahi chahiye", "everything cancel", "cancel everything"]
_MORE_WORDS = ["one more", "another", "ek aur", "aur chahiye"]
_YES = ["haan", "han", "ha", "haa", "haanji", "ji", "ji haan", "yes", "yeah", "ok", "okay", "theek hai",
        "thik hai", "chalega", "chalegi", "chal jayega", "hobe", "ho", "achha", "acha", "sure", "hmm"]
_NO = ["nahi", "nahin", "nai", "na", "no", "mat", "nope", "lagbe na"]
_NO_KEYS = {sound_key(w) for w in ("nahi", "nahin", "nai", "no", "na")}
_PER_UNIT_MARKERS = ["mein", "me", "mai", "main", "mey", "of them", "wala", "te"]  # "ek mein cheeni kam"
_WHOLE_LINE_MARKERS = ["dono", "sab", "sabhi", "all", "both", "saare", "sare"]
_CLAUSE_BREAKS = {",", sound_key("aur"), sound_key("and"), sound_key("plus"), sound_key("phir"),
                  sound_key("ar"), sound_key("then")}

_STOPWORDS = {sound_key(w) for w in """
bhaiya bhaiyya bhai bhaia dada didi uncle aunty ji sir madam boss beta sun suno listen dear
mere meri mera mujhe humko hamare hum main mai i me my we us apna
liye lie le lay lena lana lao le aana aana dena de dedo dijiye dijie dije dijiyega kar karo kardo karna
chahiye chaiye chahie please plz pls want need give get bring have will would can could
the to toh bhi hai hain ho tha thi wala wali vala vali ke ki ka ko se saath with for of in on
so ok okay haan han ha yes achha acha theek thik hmm hm accha bas sirf only just
ye yeh vo woh wahi same jaldi fast quickly abhi now please also too
hello hi namaste bolo batao kitna kitne how much price rate dam
nahi nahin nai na no not instead badal change make
debe din dao amake amar ekta
mein me mai main mey
""".split()}


@dataclass
class _Phrase:
    tokens: list[str]
    target: str  # item id or canonical modifier


def _phrases(pairs: list[tuple[str, str]]) -> list[_Phrase]:
    out = [_Phrase(tokens=[t for t in tokens(text) if t != ","], target=target) for text, target in pairs]
    out = [p for p in out if p.tokens]
    return sorted(out, key=lambda p: len(p.tokens), reverse=True)


def _contains(seq: list[str], phrase: list[str]) -> int:
    """Index of phrase inside seq, or -1."""
    n = len(phrase)
    for i in range(len(seq) - n + 1):
        if seq[i:i + n] == phrase:
            return i
    return -1


# Words that are never part of an item's name: "do pizza nahi", "ek burger cancel".
_NOT_A_NAME = {t for p in _CANCEL_PHRASES + _CANCEL_ALL + _MORE_WORDS + _YES + _NO + _PER_UNIT_MARKERS
               + _WHOLE_LINE_MARKERS for t in tokens(p) if t != ","}


def _has_any(seq: list[str], phrases: list[str]) -> bool:
    return any(_contains(seq, [t for t in tokens(p) if t != ","]) >= 0 for p in phrases)


# ---------------------------------------------------------------- matching


@dataclass
class _Mention:
    item: MenuItem | None
    heard_as: str
    start: int
    end: int  # exclusive
    confidence: float
    suggestion: MenuItem | None = None


@dataclass
class _Clause:
    toks: list[str]
    after_aur: bool = False


class _Matcher:
    def __init__(self, menu: Menu, raw: dict[str, str] | None = None) -> None:
        self.menu = menu
        self.raw = raw or {}  # sound key → the word as heard, for heard_as
        self.items = _phrases([(alias, item.id) for item in menu.items for alias in [item.name, *item.aliases]])
        mods = [(syn, canon) for canon, syns in MODIFIER_SYNONYMS.items() for syn in syns]
        for item in menu.items:  # modifiers the shop added itself
            mods += [(m, m) for m in item.modifiers]
        self.modifiers = _phrases(mods)
        self._alias_keys = [(" ".join(p.tokens), p.target) for p in self.items]

    def find_modifiers(self, toks: list[str]) -> tuple[list[str], set[int]]:
        """Canonical modifiers in the clause, and the token positions they used."""
        found: list[str] = []
        used: set[int] = set()
        for phrase in self.modifiers:
            n = len(phrase.tokens)
            for i in range(len(toks) - n + 1):
                span = set(range(i, i + n))
                if toks[i:i + n] == phrase.tokens and not span & used:
                    used |= span
                    if phrase.target not in found:
                        found.append(phrase.target)
        return found, used

    def find_items(self, toks: list[str], skip: set[int]) -> list[_Mention]:
        mentions: list[_Mention] = []
        used = set(skip)
        # 1. Exact alias matches, longest first.
        for phrase in self.items:
            n = len(phrase.tokens)
            for i in range(len(toks) - n + 1):
                span = set(range(i, i + n))
                if toks[i:i + n] == phrase.tokens and not span & used:
                    used |= span
                    item = self.menu.get(phrase.target)
                    mentions.append(_Mention(item, self._heard(toks[i:i + n]), i, i + n, 0.95))
        # 2. Fuzzy matches for leftover content words ("parath", "samoshe").
        for i, tok in enumerate(toks):
            if i in used or tok in _STOPWORDS or tok in _NOT_A_NAME or tok in NUMBERS or tok in UNITS:
                continue
            # Counted: a number just before it, looking past modifiers ("ek masala dosa").
            j = i - 1
            while j >= 0 and j in skip:
                j -= 1
            after_number = j >= 0 and (toks[j] in NUMBERS or toks[j] in UNITS or _is_digit(toks[j]))
            if len(tok) < (3 if after_number else 4):  # short counted words still count: "ek bun maska"
                continue
            best_id, best = self._closest(tok, toks[i + 1] if i + 1 < len(toks) else None)
            if best_id and best >= 0.84:
                used.add(i)
                mentions.append(_Mention(self.menu.get(best_id), self._heard([tok]), i, i + 1, round(min(best, 0.9), 2)))
            elif best_id and best >= 0.66 and after_number:
                used.add(i)
                suggestion = self.menu.get(best_id)
                mentions.append(_Mention(None, self._heard([tok]), i, i + 1, round(best * 0.8, 2), suggestion))
            elif after_number:
                # A counted thing we don't sell: flag it, never guess.
                used.add(i)
                mentions.append(_Mention(None, self._heard([tok]), i, i + 1, 0.5))
        return self._whole_names(toks, sorted(mentions, key=lambda m: m.start), used, skip)

    def _whole_names(self, toks: list[str], mentions: list[_Mention], used: set[int], mods: set[int]) -> list[_Mention]:
        """An item we don't sell keeps its whole name, as one line.

        "do paneer tikka" is 2 × "paneer tikka", not 2 × "paneer". And "2 diet
        coke" is 2 × "diet coke" with Coke as the suggestion, not 2 × "diet"
        plus a separate Coke: the operator decides whether it's the same thing.
        """
        out: list[_Mention] = []
        for m in mentions:
            if m.item is None and m.suggestion is None:
                # A modifier word right before it is part of the name: "masala dosa".
                start = m.start
                while start - 1 >= 0 and start - 1 in mods and m.end - start < 3:
                    start -= 1
                m = _Mention(None, m.heard_as, start, m.end, m.confidence)
                # Take in the words that follow: "paneer" + "tikka", up to three words in all.
                end = m.end
                while (end < len(toks) and end - m.start < 3 and end not in used
                       and toks[end] not in _STOPWORDS and toks[end] not in _NOT_A_NAME and toks[end] not in NUMBERS
                       and toks[end] not in UNITS and not _is_digit(toks[end]) and len(toks[end]) >= 2):
                    used.add(end)
                    end += 1
                m = _Mention(None, self._heard(toks[m.start:end]), m.start, end, m.confidence)
            prev = out[-1] if out else None
            if (prev and prev.item is None and prev.suggestion is None
                    and m.item is not None and prev.end == m.start):
                # "diet" + Coke: one flagged line, the menu item only a suggestion.
                out[-1] = _Mention(None, self._heard(toks[prev.start:m.end]), prev.start, m.end, 0.5, m.item)
                continue
            out.append(m)
        return out

    def _heard(self, toks: list[str]) -> str:
        words: list[str] = []
        for t in toks:
            w = self.raw.get(t, t)
            if not words or words[-1] != w:  # "parle-g" is two tokens but one word
                words.append(w)
        return " ".join(words)

    def _closest(self, tok: str, nxt: str | None) -> tuple[str | None, float]:
        best_id, best = None, 0.0
        candidates = [tok] + ([f"{tok} {nxt}"] if nxt else [])
        if len(tok) > 4 and tok.endswith("s"):  # plurals: "parathas", "samosas", "chayas"
            candidates += [sound_key(tok[:-1]), sound_key(tok[:-2])]
        for cand in candidates:
            for key, item_id in self._alias_keys:
                ratio = SequenceMatcher(None, cand, key).ratio()
                if ratio > best:
                    best_id, best = item_id, ratio
        return best_id, best


def _quantity(toks: list[str], mention: _Mention, item: MenuItem | None, skip: set[int] = frozenset()) -> float | None:
    """The number that belongs to this item, converted to the item's unit."""
    qty, unit = None, None
    # Look back up to 3 tokens, past unit words ("aadha kilo cheeni", "do plate maggi").
    i = mention.start - 1
    steps = 0
    while i >= 0 and steps < 3:
        tok = toks[i]
        if i in skip:  # "do kadak chai": look past the modifier
            pass
        elif tok in UNITS:
            unit = unit or UNITS[tok]
        elif tok in NUMBERS:
            qty = NUMBERS[tok]
            # "do sau gram" is out of scope; but "250 gram" arrives as digits.
            break
        elif _is_digit(tok):
            qty = float(tok)
            break
        elif tok not in _STOPWORDS:
            break
        i -= 1
        steps += 1
    if qty is None:
        # Number after the item: "chai teen", "samosa 2". Skip "do"/"de" (= give).
        for tok in toks[mention.end:mention.end + 2]:
            if _is_digit(tok):
                qty = float(tok)
                break
            if tok in NUMBERS and tok not in _WEAK_NUMBERS:
                qty = NUMBERS[tok]
                break
            if tok in UNITS:
                unit = unit or UNITS[tok]
    if qty is None:
        return None
    target = item.unit if item else None
    if unit == "gram" and target == "kg":
        qty /= 1000
    elif unit == "kg" and target == "gram":
        qty *= 1000
    return round(qty, 3)


def _is_digit(tok: str) -> bool:
    try:
        float(tok)
        return True
    except ValueError:
        return False


def _split_clauses(toks: list[str]) -> list[_Clause]:
    clauses: list[_Clause] = []
    current: list[str] = []
    after_aur = False
    for tok in toks:
        if tok in _CLAUSE_BREAKS:
            if current:
                clauses.append(_Clause(current, after_aur))
            current = []
            after_aur = tok != ","
            continue
        current.append(tok)
    if current:
        clauses.append(_Clause(current, after_aur))
    # "ek aur chai": a clause that is only a number belongs to the next one, as "more".
    merged: list[_Clause] = []
    carry: list[str] | None = None
    for clause in clauses:
        if carry is not None:
            clause = _Clause(carry + ["+more"] + clause.toks, clause.after_aur)
            carry = None
        if len(clause.toks) == 1 and (clause.toks[0] in NUMBERS or _is_digit(clause.toks[0])):
            carry = clause.toks
            continue
        merged.append(clause)
    if carry:
        merged.append(_Clause(carry))
    return merged


# ---------------------------------------------------------------- the reducer


@dataclass
class _State:
    lines: list[OrderLine]
    last_line_id: str | None = None
    next_id: int | None = None  # the order's line counter; None: after the highest id here

    def __post_init__(self) -> None:
        self.next_id = first_free_line_id(self.lines, self.next_id)
        if self.lines:
            self.last_line_id = self.lines[-1].id

    def find(self, mention: _Mention) -> OrderLine | None:
        for line in self.lines:
            if mention.item and line.menu_item_id == mention.item.id:
                return line
            if not mention.item and line.menu_item_id is None and line.heard_as == mention.heard_as:
                return line
        return None

    def find_item(self, item_id: str) -> OrderLine | None:
        return next((l for l in self.lines if l.menu_item_id == item_id), None)

    def add(self, mention: _Mention, qty: float) -> OrderLine:
        item = mention.item
        line = OrderLine(
            id=f"l{self.next_id}",
            menu_item_id=item.id if item else None,
            name=item.name if item else mention.heard_as,
            unit=item.unit if item else (mention.suggestion.unit if mention.suggestion else "piece"),
            heard_as=mention.heard_as,
            quantity=qty,
            confidence=mention.confidence,
            suggestion=mention.suggestion.name if mention.suggestion else None,
        )
        self.next_id += 1
        self.lines.append(line)
        return line

    def remove(self, line: OrderLine) -> None:
        self.lines = [l for l in self.lines if l.id != line.id]
        self.last_line_id = self.lines[-1].id if self.lines else None

    def last(self) -> OrderLine | None:
        return next((l for l in self.lines if l.id == self.last_line_id), None)


def _add_modifiers(line: OrderLine, mods: list[str], count: float | None) -> None:
    if not mods:
        return
    if count is not None and count < line.quantity:
        for part in line.per_unit_modifiers:
            if part.count == count:
                part.modifiers = list(dict.fromkeys(part.modifiers + mods))
                return
        line.per_unit_modifiers.append(PerUnitModifier(count=count, modifiers=mods))
        return
    for mod in mods:
        # "kam spicy" replaces "spicy" and vice versa: the latest wins.
        clash = {"kam spicy": "spicy", "spicy": "kam spicy", "cheeni kam": "extra cheeni",
                 "extra cheeni": "cheeni kam", "bina cheeni": "cheeni kam"}.get(mod)
        line.modifiers = [m for m in line.modifiers if m != clash]
        if mod not in line.modifiers:
            line.modifiers.append(mod)


def _operator_context(operator_lines: list[OperatorLine], now: float, matcher: _Matcher):
    """The item and modifiers of the operator's latest question, if recent."""
    for op in reversed(operator_lines):
        if now - op.at > 45:
            break
        toks = [t for t in tokens(op.text) if t != ","]
        mods, used = matcher.find_modifiers(toks)
        items = [m for m in matcher.find_items(toks, used) if m.item]
        if items or mods:
            return (items[0].item if items else None), mods
    return None, []


def reduce_rules(
    lines: list[OrderLine],
    utterance: str,
    operator_lines: list[OperatorLine],
    menu: Menu,
    now: float,
    next_line_id: int | None = None,
) -> list[OrderLine]:
    """Return the full updated line list for one customer. New lines are
    numbered from `next_line_id`, the order's counter, so ids are never reused."""
    # sound key → the word as the customer said it, in their own script ("चाय",
    # not "chaay"), so heard_as shows what was really said.
    raw: dict[str, str] = {}
    for word in utterance.split():
        said = word.strip(".,;:!?।॥\"'()").lower()
        for tok in tokens(said):
            if tok != ",":
                raw.setdefault(tok, said)
    matcher = _Matcher(menu, raw)
    state = _State([l.model_copy(deep=True) for l in lines], next_id=next_line_id)
    all_toks = tokens(utterance)
    flat = [t for t in all_toks if t != ","]
    if not flat:
        return state.lines

    if _has_any(flat, _CANCEL_ALL):
        return []

    op_item, op_mods = _operator_context(operator_lines, now, matcher)
    touched_any = False
    named_this_turn: str | None = None  # the last line the customer named in this utterance

    for clause in _split_clauses(all_toks):
        toks = [t for t in clause.toks if t != "+more"]
        more = "+more" in clause.toks or _has_any(toks, _MORE_WORDS)
        mods, mod_used = matcher.find_modifiers(toks)
        mentions = matcher.find_items(toks, mod_used)
        cancel = _has_any(toks, _CANCEL_PHRASES)
        free = [t for i, t in enumerate(toks) if i not in mod_used]  # "cheeni nahi" is a modifier, not a no
        bare_no = any(t in _NO_KEYS for t in free)

        if not mentions:
            if cancel:
                target = state.last()
                if target:
                    state.remove(target)
                    touched_any = True
                continue
            # Modifier-only clause: "ek mein cheeni kam", "haan, par kam spicy".
            target = None
            if named_this_turn and mods:
                # "teen chai kar do, ek mein cheeni kam": the item the customer just
                # named beats whatever the operator asked someone else about.
                target = next((l for l in state.lines if l.id == named_this_turn), None)
            elif op_item:
                target = state.find_item(op_item.id)
                # The operator offered an item ("samosa bhi?") and the customer said yes.
                if target is None and not op_mods and _has_any(toks, _YES) and not bare_no:
                    target = state.add(_Mention(op_item, op_item.name.lower(), 0, 0, 0.9), 1)
                    touched_any = True
                    continue
                if target is None and op_mods:
                    continue  # a question about someone else's item
            target = target or state.last()
            if target and mods:
                count = _per_unit_count(toks)
                _add_modifiers(target, mods, count)
                state.last_line_id = target.id
                touched_any = True
            elif target and op_mods and _has_any(toks, _YES) and not bare_no:
                _add_modifiers(target, op_mods, None)
                state.last_line_id = target.id
                touched_any = True
            continue

        for idx, mention in enumerate(mentions):
            qty = _quantity(toks, mention, mention.item, mod_used)
            existing = state.find(mention)
            my_mods = [m for m in mods if _nearest(mentions, _mod_position(toks, m, matcher)) is mention
                       and not _inside_name(mentions, _mod_position(toks, m, matcher))]

            if cancel or (bare_no and qty is None and existing is not None):
                if existing:
                    state.remove(existing)
                    touched_any = True
                continue

            if existing is None:
                line = state.add(mention, qty if qty is not None else 1)
            else:
                line = existing
                if qty is not None:
                    per_unit = my_mods and qty < line.quantity and not more and _is_partial(toks)
                    if per_unit:
                        _add_modifiers(line, my_mods, qty)
                        my_mods = []
                    elif more:
                        line.quantity = round(line.quantity + qty, 3)
                    else:
                        line.quantity = qty  # the latest quantity wins
                elif more:
                    line.quantity = round(line.quantity + 1, 3)
                line.confidence = max(line.confidence, mention.confidence) if line.menu_item_id else line.confidence
            _add_modifiers(line, my_mods, _per_unit_count(toks) if my_mods else None)
            state.last_line_id = line.id
            named_this_turn = line.id
            touched_any = True

    return state.lines


def _nearest(mentions: list[_Mention], pos: int) -> _Mention:
    """The item a modifier at `pos` belongs to; ties go to the item before it."""
    def distance(m: _Mention) -> tuple[int, int]:
        d = 0 if m.start <= pos < m.end else min(abs(pos - m.start), abs(pos - (m.end - 1)))
        return d, 0 if m.start <= pos else 1
    return min(mentions, key=distance)


def _inside_name(mentions: list[_Mention], pos: int) -> bool:
    """The modifier word is part of an unknown item's name ("masala" in "masala dosa")."""
    return any(m.item is None and m.start <= pos < m.end for m in mentions)


def _mod_position(toks: list[str], canonical: str, matcher: _Matcher) -> int:
    for phrase in matcher.modifiers:
        if phrase.target == canonical:
            pos = _contains(toks, phrase.tokens)
            if pos >= 0:
                return pos
    return -1


def _per_unit_count(toks: list[str]) -> float | None:
    """ "ek mein cheeni kam" → 1; "dono mein" → None (whole line)."""
    markers = {sound_key(m) for m in _PER_UNIT_MARKERS}
    if any(t in {sound_key(w) for w in _WHOLE_LINE_MARKERS} for t in toks):
        return None
    for i, tok in enumerate(toks[:-1]):
        if (tok in NUMBERS and tok not in _WEAK_NUMBERS or _is_digit(tok)) and toks[i + 1] in markers:
            return NUMBERS.get(tok) or float(tok)
    return None


def _is_partial(toks: list[str]) -> bool:
    """A smaller count plus a modifier is about some units, unless it's a correction."""
    corrections = ["kar do", "kar dijiye", "kar dijie", "kardo", "sirf", "only", "instead", "badal"]
    return not _has_any(toks, corrections)


# ---------------------------------------------------------------- language

# Unicode blocks, as in the fine-tuning data pipeline (scripts/data_pipeline/lib/schema.py).
# Hindi and Marathi share Devanagari; Bengali and Assamese share the Bengali block.
_SCRIPT_RANGES = {
    "devanagari": (0x0900, 0x097F), "bengali": (0x0980, 0x09FF), "gurmukhi": (0x0A00, 0x0A7F),
    "gujarati": (0x0A80, 0x0AFF), "odia": (0x0B00, 0x0B7F), "tamil": (0x0B80, 0x0BFF),
    "telugu": (0x0C00, 0x0C7F), "kannada": (0x0C80, 0x0CFF), "malayalam": (0x0D00, 0x0D7F),
    "arabic": (0x0600, 0x06FF),
}
_SCRIPT_LANGUAGE = {
    "devanagari": "hindi", "bengali": "bengali", "gurmukhi": "punjabi", "gujarati": "gujarati",
    "odia": "odia", "tamil": "tamil", "telugu": "telugu", "kannada": "kannada",
    "malayalam": "malayalam", "arabic": "urdu",
}
LANGUAGES = ("hindi", "bengali", "marathi", "tamil", "telugu", "kannada", "malayalam",
             "gujarati", "punjabi", "odia", "assamese", "urdu", "english")
# Within a shared script: ळ and common Marathi words; ৰ and ৱ are Assamese-only letters.
_MARATHI_WORDS = {"आहे", "आणि", "पाहिजे", "हवा", "हवी", "हवे", "नको", "द्या", "मला", "आम्हाला", "काय"}
_ASSAMESE_LETTERS = {"ৰ", "ৱ"}


def _script_counts(text: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for ch in text:
        code = ord(ch)
        for name, (a, b) in _SCRIPT_RANGES.items():
            if a <= code <= b:
                counts[name] = counts.get(name, 0) + 1
                break
    return counts


def detect_language(utterance: str) -> str:
    """The language of a transcript, from its script: the Indic script with the
    most letters decides; no Indic script at all is english."""
    counts = _script_counts(utterance)
    if not counts:
        return "english"
    script = max(counts, key=counts.get)
    if script == "devanagari":
        words = {w.strip(".,!?।") for w in utterance.split()}
        if "ळ" in utterance or words & _MARATHI_WORDS:
            return "marathi"
    if script == "bengali" and any(c in _ASSAMESE_LETTERS for c in utterance):
        return "assamese"
    return _SCRIPT_LANGUAGE[script]
