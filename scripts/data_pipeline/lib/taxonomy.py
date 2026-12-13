"""The 21 scenarios and 16 labelling rules: one source for prompts, sampler and README.

Drafted from the dataset spec and the server's reducer prompt; review here.
"""

from __future__ import annotations

SCENARIOS: dict[str, str] = {
    "single_item": "One item with a quantity, maybe a modifier: '2 masala dosa'.",
    "multi_item": "Several items in one breath: '2 chai aur 1 bun maska'.",
    "quantity_overwrite": "A later turn or a self-correction sets a new quantity: 'nahi nahi, 3 kar do' (latest wins).",
    "additive_more": "'ek aur' / 'innoru' / 'aankhi ek' / 'one more' adds to an existing line.",
    "item_swap": "Replace one item with another: 'chai nahi, coffee kar do' (old line removed, new line added).",
    "named_removal": "Remove a named item: 'vada cancel', 'samosa rehne do'.",
    "unnamed_removal": "Remove with no item named: 'woh cancel', 'atha venda' (the last-mentioned line goes).",
    "full_cancel": "Cancel everything: 'sab cancel', 'ellam venda' (no lines left).",
    "line_modifier": "A modifier for every unit of a line: 'dono mein cheeni kam', 'extra cheese'.",
    "per_unit_modifiers": "A modifier for some units: '3 chai, ek mein cheeni kam' (count < quantity).",
    "weight_units": "Weights in a kg/gram item's unit: '250 gram' of a kg item = 0.25, 'aadha kilo' = 0.5.",
    "verb_number": "'chai do' / 'coffee kodunga': the verb 'give' is not the number 2 (quantity 1).",
    "confusable_items": "Pick the right one of a close pair: 'chai' vs 'masala chai', 'idli' vs 'idli vada'.",
    "off_menu_soundalike": "Misheard or unknown item that sounds like a menu item: null id, suggestion = that item's name.",
    "off_menu_unrelated": "An item the shop does not sell and nothing sounds like it: null id, suggestion null.",
    "operator_yes": "The operator asked or offered ('vada kuda?'); the customer says yes ('ஆமா', 'haan'): apply it.",
    "operator_no": "The operator asked; the customer says no ('nahi', 'venda'): nothing changes.",
    "operator_yes_with_change": "'haan, par kam spicy' / 'yes but less': apply the customer's version, not the offer.",
    "non_order_turn": "Small talk, a price question, talking to a friend: lines stay exactly as they were.",
    "crosstalk_bleed": "A fragment of the operator's question leaks into customer_said, or background chatter; ignore it.",
    "stale_operator_context": "operator_recent holds an old line or one to another customer; the customer is not answering it.",
}

RULES: list[str] = [
    "order_after is the customer's FULL order after the turn: every line, not just the change.",
    "Kept lines keep their id. A new line takes the next number from the order's counter (l1, l2, ...); "
    "a removed line's id is never used again. (Training targets write null for new lines; the server numbers them.)",
    "The latest quantity wins. Only explicit 'one more' phrases (ek aur, innoru, aankhi ek, inkokati, one more) add.",
    "A named removal drops that line; an unnamed removal drops the line mentioned last; a full cancel leaves no lines.",
    "per_unit_modifiers is for some units only: 0 < count < quantity, its modifiers never repeat the line's modifiers, "
    "counts never add up to more than the quantity. A modifier for every unit goes in modifiers.",
    "Modifiers are short lowercase Roman phrases, using the menu's own modifier names when one fits.",
    "Quantities are in the menu item's unit: 250 gram of a kg item is 0.25; half kilo of a gram item is 500.",
    "A verb meaning 'give' (do, de, kodu, dao, dya) right after an item is not a number: 'chai do' is 1 chai.",
    "Off-menu: menu_item_id null, confidence <= 0.6, heard_as as heard; suggestion is the exact menu item name "
    "(same spelling and case) only when the heard word SOUNDS like it, a likely mishearing ('samoosa' -> 'Samosa'). "
    "A different dish the shop could offer instead is not a suggestion: use null.",
    "On-menu lines: confidence >= 0.75, and >= 0.9 only when both item and quantity are clear.",
    "heard_as is the customer's own word for the item, as transcribed (script kept).",
    "After an operator question or offer: yes applies it to the item asked about, no changes nothing, "
    "'yes but X' applies X.",
    "Only act on an operator line the customer is answering: recent (under ~30 s) and relevant. Old lines "
    "(over ~60 s) or lines meant for someone else change nothing.",
    "A non-order turn returns the previous lines exactly, unchanged.",
    "Operator words that leak into customer_said (bleed-through) and background chatter are not the customer's order.",
    "language is the customer's language. Text with no Indic script is english; otherwise the language must use "
    "the script in the text (Devanagari: hindi/marathi, Bengali script: bengali/assamese, Arabic: urdu).",
]

NOISE_LEVELS = {
    "low": "Clean transcript; at most one small ASR slip.",
    "medium": "A couple of ASR slips: a misspelt item, a dropped word, a repeated filler.",
    "high": "Noisy: misheard words, broken phrases, a stray word from the street, wrong word boundaries.",
}

ADDRESS_WORDS = {
    "hindi": "भैया", "marathi": "भाऊ / दादा", "bengali": "দাদা", "tamil": "அண்ணா", "telugu": "అన్నా",
    "kannada": "ಅಣ್ಣ", "malayalam": "ചേട്ടാ", "gujarati": "ભાઈ", "punjabi": "ਪਾਜੀ", "odia": "ଭାଇ",
    "assamese": "দাদা", "urdu": "بھائی", "english": "boss / anna / bhaiya",
}

assert len(SCENARIOS) == 21 and len(RULES) == 16
