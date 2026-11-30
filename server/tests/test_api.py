"""REST and socket flow, keyless (basic mode): what a judge's fresh checkout does."""

import pytest
from fastapi.testclient import TestClient

from app.counter import counter
from app.main import app


@pytest.fixture()
def client():
    # No `with`: skip the startup warm-up (model downloads) in tests.
    c = TestClient(app)
    c.post("/api/reset?clear_hisaab=true")
    yield c


def say(client, text, customer_id=None):
    body = {"text": text} | ({"customer_id": customer_id} if customer_id else {})
    r = client.post("/api/simulate/utterance", json=body)
    assert r.status_code == 200, r.text
    return r.json()["order"]


def test_settings_basic_by_default_and_smart_reports_missing_keys(client):
    body = client.get("/api/settings").json()
    assert body["smart_mode"] is False and body["message"] is None
    assert body["components"]["reducer"]["active"] == "Rule-based (local)"

    body = client.put("/api/settings", json={"smart_mode": True}).json()
    assert body["smart_mode"] is True
    assert body["missing_keys"] == ["SARVAM_API_KEY", "GEMINI_API_KEY"]
    assert body["message"] == "Smart mode: SARVAM_API_KEY, GEMINI_API_KEY not set"
    # Missing keys fall back to basic, so the counter keeps working.
    assert body["components"]["transcription"]["active"].startswith("Whisper")
    assert say(client, "do chai")["total"] == 40
    client.put("/api/settings", json={"smart_mode": False})


def test_tts_without_key_tells_browser_to_speak(client):
    r = client.post("/api/tts", json={"text": "Do chai. Total 40 rupaye.", "language": "hinglish"})
    assert r.status_code == 503
    assert r.json()["fallback"] == "browser"


def test_order_lifecycle_and_hisaab(client):
    order = say(client, "do kadak chai aur ek bun maska")
    assert order["customer_id"] == "C1" and order["total"] == 70
    order = say(client, "nahi nahi, teen chai kar do, ek mein cheeni kam", "C1")
    assert order["id"] == "o1" and order["total"] == 90  # same slip, no duplicate

    r = client.post("/api/orders/o1/confirm").json()
    assert r["order"]["status"] == "confirmed"
    assert r["read_back"]["text"].startswith("Teen Chai kadak, ek Bun maska. Total 90 rupaye")

    assert client.post("/api/orders/o1/paid").json()["order"]["status"] == "paid"
    day = client.get("/api/hisaab").json()
    assert day["total_sales"] == 90 and day["order_count"] == 1 and day["edit_rate"] == 0
    assert day["top_items"][0]["name"] == "Chai"

    # The same customer ordering again gets a fresh slip.
    assert say(client, "ek samosa", "C1")["id"] == "o2"


def test_confirm_empty_and_missing(client):
    assert client.post("/api/orders/nope/confirm").status_code == 404
    say(client, "bhaiya")  # nothing orderable
    assert client.post("/api/orders/o1/confirm").status_code == 409


def test_accept_suggestion_counts_as_edit(client):
    order = say(client, "do samoosaa")
    line = order["lines"][0]
    assert line["needs_review"] and line["suggestion"] == "Samosa" and line["menu_item_id"] is None
    r = client.patch(f"/api/orders/o1/lines/{line['id']}", json={"accept_suggestion": True})
    fixed = r.json()["orders"][0]["lines"][0]
    assert fixed["menu_item_id"] == "samosa" and not fixed["needs_review"] and fixed["line_total"] == 30
    client.post("/api/orders/o1/confirm")
    client.post("/api/orders/o1/paid")
    assert client.get("/api/hisaab").json()["edit_rate"] == 1


def test_move_line_and_merge(client):
    say(client, "ek maggi aur do chai")  # C1, o1
    say(client, "ek coke")  # C2, o2
    o1 = counter.orders["o1"]
    chai = next(l for l in o1.lines if l.menu_item_id == "chai")
    orders = client.patch(f"/api/orders/o1/lines/{chai.id}", json={"move_to_customer": "C2"}).json()["orders"]
    assert [l["name"] for l in orders[0]["lines"]] == ["Maggi"]
    assert sorted(l["name"] for l in orders[1]["lines"]) == ["Chai", "Coke"]

    source, target = client.post("/api/orders/merge", json={"from_order_id": "o2", "into_order_id": "o1"}).json()["orders"]
    assert source["status"] == "discarded"
    assert target["total"] == 50 + 40 + 40


def test_operator_question_answer_lands_on_slip(client):
    say(client, "ek maggi extra cheese")
    client.post("/api/simulate/operator", json={"text": "Maggi spicy chalega?"})
    order = say(client, "haan, par kam spicy", "C1")
    assert order["lines"][0]["modifiers"] == ["extra cheese", "kam spicy"]


def test_menu_round_trip(client):
    menu = client.get("/api/menu").json()
    menu["items"].append({"id": "pakoda", "name": "Pakoda", "price": 25, "unit": "plate", "aliases": ["pakode"]})
    assert client.put("/api/menu", json=menu).status_code == 200
    order = say(client, "do pakode")
    assert order["lines"][0]["menu_item_id"] == "pakoda" and order["total"] == 50
    menu["items"] = menu["items"][:-1]
    client.put("/api/menu", json=menu)


def test_socket_snapshot_and_replay_save(client):
    say(client, "do chai")
    with client.websocket_connect("/ws/counter") as ws:
        assert ws.receive_json() == {"type": "speaker.new", "customer_id": "C1", "color": "marigold"}
        assert ws.receive_json()["order"]["total"] == 40
        ws.send_json({"type": "pause"})
    saved = client.post("/api/replays", json={"name": "test run"}).json()
    assert saved["name"] == "test-run" and saved["events"] >= 3
    replay = client.get("/api/replays/test-run").json()
    assert replay[0]["event"]["type"] == "speaker.new" and "at" in replay[0]


def test_shop_settings_validate_and_persist(client):
    assert client.get("/api/shop").json()["upi_vpa"] == ""  # no UPI ID yet: demo QR
    r = client.put("/api/shop", json={"upi_vpa": "sharmachai@okaxis", "shop_name": "  Sharma   Chai  "})
    assert r.status_code == 200 and r.json() == {"upi_vpa": "sharmachai@okaxis", "shop_name": "Sharma Chai"}
    assert client.get("/api/settings").json()["shop"]["upi_vpa"] == "sharmachai@okaxis"
    assert client.put("/api/shop", json={"upi_vpa": "not a vpa", "shop_name": "X"}).status_code == 422
    client.put("/api/shop", json={"upi_vpa": "", "shop_name": "OrderSuno"})


def _pcm16(seconds, amplitude):
    import numpy as np
    rng = np.random.default_rng(0)
    t = np.arange(int(16000 * seconds)) / 16000
    wave = amplitude * (np.sin(2 * np.pi * 180 * t) + 0.3 * rng.standard_normal(len(t)))
    return (np.clip(wave, -1, 1) * 32767).astype("<i2").tobytes()


def test_enroll_rejects_silence(client):
    r = client.post("/api/operator/enroll", files={"file": ("voice.pcm", _pcm16(10, 0.0005), "application/octet-stream")})
    assert r.status_code == 422 and "speech" in r.json()["detail"]


def test_enroll_saves_voice(client):
    from app.config import settings
    if not settings.speaker_model_path.exists():
        pytest.skip("speaker model not downloaded")
    r = client.post("/api/operator/enroll", files={"file": ("voice.pcm", _pcm16(10, 0.3), "application/octet-stream")})
    assert r.status_code == 200 and r.json()["enrolled"] is True
    assert client.get("/api/operator").json() == {"enrolled": True}
    from app.shop import setup_store
    assert setup_store.load_voice() is not None  # survives a restart
    assert client.delete("/api/operator/enroll").json() == {"enrolled": False}
    assert setup_store.load_voice() is None
