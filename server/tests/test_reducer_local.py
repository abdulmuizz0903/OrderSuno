"""The local reducer backend (vLLM or any OpenAI-compatible server), against a fake server."""

import asyncio
import json

import httpx
import pytest

from app import config
from app.config import settings
from app.menu import DEFAULT_MENU
from app.models import OperatorLine, OrderLine
from app.reducer import llm


def _order(lines, language="hindi"):
    return {"lines": lines, "language": language}


def _line(**kw):
    base = {"id": None, "menu_item_id": "chai", "heard_as": "chai", "quantity": 1, "modifiers": [],
            "per_unit_modifiers": [], "confidence": 0.95, "suggestion": None}
    return {**base, **kw}


@pytest.fixture
def local(monkeypatch):
    """Route the reducer to a fake OpenAI-compatible server; returns the request log and a reply setter."""
    monkeypatch.setattr(settings, "reducer_backend", "local")
    monkeypatch.setattr(settings, "local_llm_model", "ordersuno-e2b")
    monkeypatch.setattr(llm, "_local_schema_supported", True)
    state = {"requests": [], "replies": []}

    def handler(request: httpx.Request) -> httpx.Response:
        state["requests"].append(json.loads(request.content))
        return state["replies"].pop(0)

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler), base_url="http://fake/v1/")
    monkeypatch.setattr(llm, "_get_local_client", lambda: client)
    return state


def _chat(content, finish="stop"):
    return httpx.Response(200, json={"choices": [{"message": {"role": "assistant", "content": content},
                                                  "finish_reason": finish}]})


def test_request_matches_the_training_format(local):
    local["replies"].append(_chat(json.dumps(_order([
        _line(id="l1", quantity=3, per_unit_modifiers=[{"count": 1, "modifiers": ["cheeni kam"]}]),
        _line(menu_item_id="samosa", heard_as="samose", quantity=2),
    ]))))
    current = [OrderLine(id="l1", menu_item_id="chai", name="Chai", unit="cup", heard_as="chai", quantity=2)]
    ops = [OperatorLine(text="Chai kadak?", at=10.0)]

    lines, language = asyncio.run(llm.reduce_llm(current, "teen chai, do samose", ops, DEFAULT_MENU, 12.0, 4))

    body = local["requests"][0]
    assert body["model"] == "ordersuno-e2b" and body["temperature"] == 0
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert body["response_format"]["type"] == "json_schema"
    system, user = body["messages"]
    assert system["role"] == "system" and system["content"] == llm.REDUCER_SYSTEM_PROMPT + llm._menu_json(DEFAULT_MENU)
    assert json.loads(user["content"]) == {
        "current_order": [{"id": "l1", "menu_item_id": "chai", "heard_as": "chai", "quantity": 2.0,
                           "modifiers": [], "per_unit_modifiers": []}],
        "operator_recent": [{"text": "Chai kadak?", "seconds_ago": 2.0}],
        "customer_said": "teen chai, do samose"}
    chai, samosa = lines
    assert chai.id == "l1" and chai.quantity == 3 and chai.per_unit_modifiers[0].count == 1
    assert samosa.id == "l4" and samosa.name == "Samosa"  # numbered from the order's counter
    assert language == "hindi"


def test_falls_back_to_json_object_when_schema_is_unsupported(local):
    local["replies"] += [httpx.Response(400, text="response_format json_schema is not supported"),
                         _chat("```json\n" + json.dumps(_order([_line()], "english")) + "\n```")]
    lines, language = asyncio.run(llm.reduce_llm([], "one chai", [], DEFAULT_MENU, 0.0))
    assert [r["response_format"]["type"] for r in local["requests"]] == ["json_schema", "json_object"]
    assert lines[0].menu_item_id == "chai" and language == "english"
    assert llm._local_schema_supported is False  # remembered for the next turn


def test_thinking_text_is_ignored(local):
    local["replies"].append(_chat("<think>he wants tea</think>" + json.dumps(_order([_line()]))))
    lines, _ = asyncio.run(llm.reduce_llm([], "ek chai", [], DEFAULT_MENU, 0.0))
    assert lines[0].menu_item_id == "chai"


@pytest.mark.parametrize("reply, message", [
    (httpx.Response(503, text="model loading"), "HTTP 503"),
    (_chat('{"lines": [', finish="length"), "ran out of tokens"),
    (_chat("I cannot help with that"), "no JSON"),
])
def test_failures_raise_so_the_rule_reducer_takes_over(local, reply, message):
    local["replies"].append(reply)
    with pytest.raises(RuntimeError, match=message):
        asyncio.run(llm.reduce_llm([], "ek chai", [], DEFAULT_MENU, 0.0))


def test_local_backend_needs_no_gemini_key(monkeypatch):
    monkeypatch.setattr(settings, "smart_mode", True)
    monkeypatch.setattr(settings, "gemini_api_key", "")
    monkeypatch.setattr(settings, "reducer_backend", "local")
    monkeypatch.setattr(settings, "local_llm_model", "gemma-4-e2b")
    assert config.use_smart_reducer()
    assert config.reducer_timeout_s() == settings.local_llm_timeout_s
    status = config.component_status()["reducer"]
    assert status["smart"] and status["missing_key"] is None and "gemma-4-e2b" in status["active"]
    monkeypatch.setattr(settings, "reducer_backend", "gemini")
    assert not config.use_smart_reducer()  # back on Gemini, which has no key here
