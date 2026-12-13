"""Reducer fixtures: mind changes, cancels, weights, per-unit
modifiers, Bengali numbers, operator questions and items not on the menu.

Each fixture plays a list of utterances into one customer's slip and checks
the final lines as {name: (quantity, modifiers, per_unit)}.
"""

import pytest

from app.menu import DEFAULT_MENU
from app.models import OperatorLine
from app.reducer.pricing import price_order
from app.reducer.rules import detect_language, reduce_rules
from app.models import Order

MENU = DEFAULT_MENU


def run(utterances, operator=None):
    lines = []
    for i, text in enumerate(utterances):
        ops = [OperatorLine(text=o, at=float(i)) for o in (operator or {}).get(i, [])]
        lines = reduce_rules(lines, text, ops, MENU, now=float(i) + 1)
    return lines


def summary(lines):
    out = {}
    for l in lines:
        pu = [(p.count, tuple(p.modifiers)) for p in l.per_unit_modifiers]
        out[l.menu_item_id or f"?{l.heard_as}"] = (l.quantity, tuple(l.modifiers), tuple(pu))
    return out


CASES = [
    ("simple hinglish", ["do kadak chai aur ek bun maska"],
     {"chai": (2, ("kadak",), ()), "bun-maska": (1, (), ())}),
    ("mind change sets quantity", ["do kadak chai aur ek bun maska", "nahi nahi, teen chai kar do"],
     {"chai": (3, ("kadak",), ()), "bun-maska": (1, (), ())}),
    ("per unit modifier", ["teen chai, ek mein cheeni kam"],
     {"chai": (3, (), ((1, ("cheeni kam",)),))}),
    ("per unit without comma", ["teen chai ek mein cheeni kam"],
     {"chai": (3, (), ((1, ("cheeni kam",)),))}),
    ("weight half kilo", ["aadha kilo cheeni"], {"sugar": (0.5, (), ())}),
    ("grams convert to kg", ["250 gram cheeni"], {"sugar": (0.25, (), ())}),
    ("cancel with rehne do", ["do samosa aur ek chai", "samosa rehne do"], {"chai": (1, (), ())}),
    ("cancel with nahi chahiye", ["ek maggi aur do chai", "maggi nahi chahiye"], {"chai": (2, (), ())}),
    ("hatao the last item", ["ek coke", "hatao"], {}),
    ("cancel everything", ["do chai", "sab cancel"], {}),
    ("bengali numbers", ["dui cha aar tin singara"], {"chai": (2, (), ()), "samosa": (3, (), ())}),
    ("devanagari transcript", ["दो चाय और एक समोसा"], {"chai": (2, (), ()), "samosa": (1, (), ())}),
    ("english words", ["I want a fried rice and a coke"], {"fried-rice": (1, (), ()), "coke": (1, (), ())}),
    ("one more adds", ["do chai", "ek aur chai"], {"chai": (3, (), ())}),
    ("modifier on existing item", ["ek maggi", "maggi mein extra cheese"], {"maggi": (1, ("extra cheese",), ())}),
    ("not on the menu is flagged", ["do pakode"], {"?pakode": (2, (), ())}),
    ("verb do is not two", ["chai do"], {"chai": (1, (), ())}),
    ("number after item", ["samosa 3"], {"samosa": (3, (), ())}),
    ("dedh plate", ["dedh plate maggi"], {"maggi": (1.5, (), ())}),
    ("cheeni nahi is a modifier", ["ek chai", "chai mein cheeni nahi"], {"chai": (1, ("bina cheeni",), ())}),
    ("kam spicy replaces spicy", ["ek maggi spicy", "maggi kam spicy"], {"maggi": (1, ("kam spicy",), ())}),
]


@pytest.mark.parametrize("name,utterances,expected", CASES, ids=[c[0] for c in CASES])
def test_fixture(name, utterances, expected):
    assert summary(run(utterances)) == expected


def test_operator_question_yes_lands_on_asked_item():
    lines = run(["ek maggi extra cheese", "haan"], operator={1: ["Maggi spicy chalega?"]})
    assert summary(lines) == {"maggi": (1, ("extra cheese", "spicy"), ())}


def test_operator_question_yes_but_less():
    lines = run(["ek maggi extra cheese", "haan, par kam spicy"], operator={1: ["Maggi spicy chalega?"]})
    assert summary(lines) == {"maggi": (1, ("extra cheese", "kam spicy"), ())}


def test_operator_question_no_changes_nothing():
    lines = run(["ek maggi", "nahi"], operator={1: ["Maggi spicy chalega?"]})
    assert summary(lines) == {"maggi": (1, (), ())}


def test_operator_offer_accepted():
    lines = run(["do chai", "haan ji"], operator={1: ["Samosa bhi chahiye?"]})
    assert summary(lines) == {"chai": (2, (), ()), "samosa": (1, (), ())}


def test_recording_turns():
    """The five turns Whisper produced from the field recording."""
    c1 = run(["So, three samosas and three chai.", "Bhaiya, chaar samosa kar dijiye."])
    assert summary(c1) == {"samosa": (4, (), ()), "chai": (3, (), ())}
    c2 = run(["Mere le do parath hai aur do koffi.", "Meri ek koffi cheeni ke bagaar."])
    assert summary(c2) == {"paratha": (2, (), ()), "coffee": (2, (), ((1, ("bina cheeni",)),))}
    c3 = run(["Listen, dear, I want a fried rice and a coke."])
    assert summary(c3) == {"fried-rice": (1, (), ()), "coke": (1, (), ())}


def test_misheard_item_gets_a_suggestion():
    (line,) = run(["do samoosaa"])
    assert line.menu_item_id is None and line.suggestion == "Samosa" and line.heard_as == "samoosaa"
    assert line.quantity == 2 and line.confidence < 0.75


def test_flags_and_pricing():
    lines = run(["do samoosaa aur do pakode"])
    order = price_order(Order(id="o1", customer_id="C1", color="marigold", lines=lines), MENU)
    by = {l.heard_as: l for l in order.lines}
    pakode = by["pakode"]
    assert pakode.menu_item_id is None and pakode.needs_review and pakode.line_total == 0
    # Flagged with a suggestion: free until the operator accepts it (never charge a guess).
    samosa = by["samoosaa"]
    assert samosa.menu_item_id is None and samosa.suggestion == "Samosa" and samosa.needs_review
    assert samosa.line_total == 0 and samosa.unit == "piece"
    assert order.total == 0


@pytest.mark.parametrize("text, name, qty, suggestion", [
    ("do paneer tikka", "paneer tikka", 2, None),      # the whole name, not just "paneer"
    ("ek bread omelette", "bread omelette", 1, None),
    ("ek masala dosa", "masala dosa", 1, None),        # "masala" is a chai modifier, but here it's the name
    ("2 diet coke", "diet coke", 2, "Coke"),           # one line, Coke only a suggestion
    ("ek special chai", "special chai", 1, "Chai"),
    ("do momos dena bhaiya", "momos", 2, None),        # "dena bhaiya" is not part of the name
])
def test_item_not_on_menu_keeps_its_whole_name(text, name, qty, suggestion):
    (line,) = run([text])
    order = price_order(Order(id="o1", customer_id="C1", color="marigold", lines=[line]), MENU)
    line = order.lines[0]
    assert (line.name, line.quantity, line.suggestion) == (name, qty, suggestion)
    assert line.menu_item_id is None and line.needs_review and line.line_total == 0 and line.modifiers == []


@pytest.mark.parametrize("heard, menu_name, translated", [
    ("காபி", "Coffee", True),        # another language and script
    ("चाय", "Chai", True),
    ("tea", "Chai", True),            # another word, same script
    ("noodles", "Maggi", True),
    ("chay", "Chai", False),          # the same word, spelt differently
    ("samose", "Samosa", False),
    ("cutting chai", "Chai", False),
    ("vadapav", "Vada pav", False),
])
def test_translation_is_spotted(heard, menu_name, translated):
    from app.reducer.pricing import is_translation
    assert is_translation(heard, menu_name) is translated


def test_order_in_mother_tongue_is_marked_translated():
    lines = run(["दो चाय और एक samosa"])
    order = price_order(Order(id="o1", customer_id="C1", color="marigold", lines=lines), MENU)
    by = {l.menu_item_id: l for l in order.lines}
    assert by["chai"].translated and by["chai"].heard_as == "चाय" and by["chai"].name == "Chai"
    assert not by["samosa"].translated
    assert order.total == 2 * 20 + 15  # translated lines are priced like any other


def test_loose_guess_is_not_charged():
    lines = run(["ek pasta aur ek samosa"])
    order = price_order(Order(id="o1", customer_id="C1", color="marigold", lines=lines), MENU)
    pasta, samosa = order.lines
    assert pasta.name == "pasta" and pasta.line_total == 0 and pasta.needs_review
    assert samosa.menu_item_id == "samosa" and order.total == samosa.line_total == 15


def test_off_menu_name_stops_at_cancel_words():
    assert run(["do pizza nahi chahiye"]) == []
    assert run(["do paneer tikka", "paneer tikka cancel"]) == []


def test_pricing_modifier_surcharge_and_per_unit():
    lines = run(["do maggi extra cheese", "teen paratha, ek mein extra butter"])
    order = price_order(Order(id="o1", customer_id="C1", color="marigold", lines=lines), MENU)
    totals = {l.menu_item_id: l.line_total for l in order.lines}
    assert totals == {"maggi": 2 * 60, "paratha": 3 * 40 + 10}
    assert order.total == 250


@pytest.mark.parametrize("text, language", [
    ("do chai aur ek samosa", "english"),  # no Indic script: english, even in Roman Hindi
    ("two teas please", "english"),
    ("", "english"),
    ("दो chai और एक samosa", "hindi"),
    ("मला दोन chai हवा", "marathi"),
    ("দুটো cha আর একটা singara", "bengali"),
    ("দুটা চাহ দিয়ক, এটা ৰুটি", "assamese"),
    ("இரண்டு coffee கொடுங்க", "tamil"),
    ("రెండు chai ఇవ్వండి", "telugu"),
    ("ಎರಡು coffee ಕೊಡಿ", "kannada"),
    ("രണ്ട് chai തരൂ", "malayalam"),
    ("બે chai આપો", "gujarati"),
    ("ਦੋ chai ਦਿਓ", "punjabi"),
    ("ଦୁଇଟା chai ଦିଅ", "odia"),
    ("دو chai دیجیے", "urdu"),
    ("ek चाय, two சமோசா", "tamil"),  # mixed: the script with the most letters wins
])
def test_language(text, language):
    assert detect_language(text) == language


def test_language_values_match_the_contract():
    from app.reducer.rules import LANGUAGES
    assert len(LANGUAGES) == 13 and "english" in LANGUAGES and "hinglish" not in LANGUAGES


def test_rule_reducer_never_reuses_a_removed_id():
    lines = reduce_rules([], "ek chai aur ek samosa", [], MENU, now=1.0)
    assert [(l.id, l.menu_item_id) for l in lines] == [("l1", "chai"), ("l2", "samosa")]
    lines = [l for l in lines if l.id != "l2"]  # the operator removed l2
    # The order's counter says l2 was issued, so the next new line is l3.
    lines = reduce_rules(lines, "ek coke", [], MENU, now=2.0, next_line_id=3)
    assert [(l.id, l.menu_item_id) for l in lines] == [("l1", "chai"), ("l3", "coke")]


def test_digits_and_plurals():
    lines = run(["3 Samosas and 3 Chayas", "2 parathas"])
    assert summary(lines) == {"samosa": (3, (), ()), "chai": (3, (), ()), "paratha": (2, (), ())}


def test_unknown_word_after_digit_is_flagged():
    (line,) = run(["2 jalebis"])
    assert line.menu_item_id is None and line.heard_as == "jalebis" and line.quantity == 2
    assert line.confidence < 0.75  # pricing turns this into needs_review: true


def test_own_item_beats_operator_question_about_someone_else():
    """The demo script: the operator just asked C2 about Maggi, then C1 corrects their chai."""
    lines = run(["do kadak chai aur ek bun maska", "Nahi nahi, teen chai kar do, ek mein cheeni kam."],
                operator={1: ["Maggi spicy chalega?"]})
    assert summary(lines) == {"chai": (3, ("kadak",), ((1, ("cheeni kam",)),)), "bun-maska": (1, (), ())}
