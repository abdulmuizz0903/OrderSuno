"""The Gemini reducer's request and response handling, with a fake client
(no network, no key). The real SDK builds the config and the JSON schema."""

import asyncio
from types import SimpleNamespace

from google.genai import _transformers, types

from app.menu import DEFAULT_MENU
from app.models import OperatorLine, OrderLine
from app.reducer import llm


class FakeModels:
    def __init__(self, result):
        self.result = result
        self.calls = []

    async def generate_content(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        return self.result


def fake_client(monkeypatch, result):
    models = FakeModels(result)
    monkeypatch.setattr(llm, "_get_client", lambda: SimpleNamespace(aio=SimpleNamespace(models=models)))
    return models


def test_schema_is_accepted_by_the_sdk():
    schema = _transformers.t_schema(None, llm.LlmOrder)
    assert schema is not None


def test_request_shape_and_validation(monkeypatch):
    parsed = llm.LlmOrder(language="hindi", lines=[
        llm.LlmLine(id="l1", menu_item_id="chai", heard_as="chai", quantity=3, modifiers=["Kadak"],
                    per_unit_modifiers=[{"count": 1, "modifiers": ["cheeni kam"]}], confidence=0.95, suggestion=None),
        llm.LlmLine(id=None, menu_item_id="momo", heard_as="momo", quantity=2, modifiers=[],
                    per_unit_modifiers=[], confidence=0.9, suggestion=None),  # not on our menu
        llm.LlmLine(id=None, menu_item_id=None, heard_as="samoosa", quantity=1, modifiers=[],
                    per_unit_modifiers=[], confidence=0.6, suggestion="Samosa"),
    ])
    models = fake_client(monkeypatch, SimpleNamespace(parsed=parsed, text=None, candidates=[]))
    current = [OrderLine(id="l1", menu_item_id="chai", name="Chai", unit="cup", heard_as="chai", quantity=2)]
    ops = [OperatorLine(text="Chai kadak?", at=10.0)]

    lines, language = asyncio.run(llm.reduce_llm(current, "teen chai, ek mein cheeni kam", ops, DEFAULT_MENU, 12.0))

    call = models.calls[0]
    assert isinstance(call["config"], types.GenerateContentConfig)
    assert call["config"].response_schema is llm.LlmOrder
    assert '"seconds_ago": 2.0' in call["contents"] and "Chai kadak?" in call["contents"]
    assert language == "hindi"
    chai, momo, samosa = lines
    assert chai.id == "l1" and chai.quantity == 3 and chai.modifiers == ["kadak"]
    assert chai.per_unit_modifiers[0].count == 1
    assert momo.menu_item_id is None and momo.confidence <= 0.5  # an id we don't sell gets flagged
    assert samosa.id == "l3" and samosa.suggestion == "Samosa"


def test_falls_back_to_text_when_parsed_is_missing(monkeypatch):
    text = '{"language": "english", "lines": [{"id": null, "menu_item_id": "coke", "heard_as": "coke", ' \
           '"quantity": 1, "modifiers": [], "per_unit_modifiers": [], "confidence": 0.9, "suggestion": null}]}'
    fake_client(monkeypatch, SimpleNamespace(parsed=None, text=text, candidates=[]))
    lines, language = asyncio.run(llm.reduce_llm([], "one coke", [], DEFAULT_MENU, 0.0))
    assert language == "english" and lines[0].menu_item_id == "coke"


def test_suggestion_must_sound_like_what_was_heard(monkeypatch):
    def line(heard, suggestion):
        return llm.LlmLine(id=None, menu_item_id=None, heard_as=heard, quantity=2, modifiers=[],
                           per_unit_modifiers=[], confidence=0.5, suggestion=suggestion)
    parsed = llm.LlmOrder(language="hindi", lines=[line("silver", "Chai"), line("samoosa", "samosa"),
                                                      line("पकोड़ा", "Samosa")])
    fake_client(monkeypatch, SimpleNamespace(parsed=parsed, text=None, candidates=[]))
    silver, samosa, pakoda = asyncio.run(llm.reduce_llm([], "x", [], DEFAULT_MENU, 0.0))[0]
    assert silver.suggestion is None and pakoda.suggestion is None
    assert samosa.suggestion == "Samosa"


def test_new_lines_never_reuse_a_removed_id():
    """l2 was issued and removed: the model's id-null line becomes l3, and a
    stale "l2" from the model is not trusted either."""
    def line(id_, item):
        return llm.LlmLine(id=id_, menu_item_id=item, heard_as=item, quantity=1, modifiers=[],
                           per_unit_modifiers=[], confidence=0.95, suggestion=None)
    current = [OrderLine(id="l1", menu_item_id="chai", name="Chai", unit="cup", heard_as="chai", quantity=1)]
    result = llm.LlmOrder(language="english", lines=[line("l1", "chai"), line(None, "coke"), line("l2", "samosa")])
    lines = llm._to_lines(result, current, DEFAULT_MENU, next_line_id=3)
    assert [(l.id, l.menu_item_id) for l in lines] == [("l1", "chai"), ("l3", "coke"), ("l4", "samosa")]


def test_prompt_states_the_training_contract():
    prompt = llm.REDUCER_SYSTEM_PROMPT
    assert "hinglish" not in prompt
    assert "hindi, bengali, marathi, tamil, telugu, kannada, malayalam, gujarati, punjabi, odia, assamese, urdu, english" in prompt
    assert "confidence 0.6 or lower" in prompt and "at least 0.75" in prompt
    assert "Use null for a new line." in prompt
