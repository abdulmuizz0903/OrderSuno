"""REST and socket flow, keyless (basic mode): what a judge's fresh checkout does."""

import pytest
from fastapi.testclient import TestClient

from app.counter import counter
from app.main import app


OWNER = {"username": "owner", "password": "chai-garam-hai"}


def log_in(c, creds=OWNER):
    if c.get("/api/auth/status").json()["needs_setup"]:
        r = c.post("/api/auth/setup", json=creds)
    else:
        r = c.post("/api/auth/login", json=creds)
    assert r.status_code == 200, r.text
    return c


@pytest.fixture()
def client():
    # No `with`: skip the startup warm-up (model downloads) in tests.
    c = log_in(TestClient(app))
    c.post("/api/reset?clear_hisaab=true")
    yield c


def say(client, text, customer_id=None):
    body = {"text": text} | ({"customer_id": customer_id} if customer_id else {})
    r = client.post("/api/simulate/utterance", json=body)
    assert r.status_code == 200, r.text
    return r.json()["order"]


def test_settings_report_missing_keys_and_have_no_switch(client):
    body = client.get("/api/settings").json()
    assert "smart_mode" not in body
    assert body["missing_keys"] == ["SARVAM_API_KEY", "GEMINI_API_KEY"]
    assert body["message"] == "SARVAM_API_KEY, GEMINI_API_KEY not set"
    # Without keys every part runs on its local fallback, so the counter keeps working.
    assert body["components"]["reducer"]["active"] == "Rule-based (local)"
    assert body["components"]["transcription"]["active"].startswith("Whisper")
    assert body["reducer"] == {"backend": "rules", "label": "Rules"}
    assert client.put("/api/settings", json={"smart_mode": False}).status_code == 405  # no switch any more
    assert say(client, "do chai")["total"] == 40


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


def test_past_days_list(client):
    from app.db import db
    say(client, "do chai")          # o1: paid today
    client.post("/api/orders/o1/paid")
    say(client, "ek samosa")        # o2: discarded today
    client.post("/api/orders/o2/discard")
    say(client, "ek maggi")         # o3: still open
    client.post("/api/orders/o1/paid")
    with db.tx() as conn:           # an order paid yesterday
        conn.execute("UPDATE orders SET day = '2026-01-01' WHERE order_id = 'o3'")
    days = client.get("/api/hisaab/days").json()
    assert [d["date"] for d in days][-1] == "2026-01-01"  # newest first
    today = days[0]
    assert today["orders"] == 2 and today["paid"] == 1 and today["sales"] == 40 and today["discarded"] == 1
    assert days[-1] == {"date": "2026-01-01", "orders": 1, "paid": 0, "sales": 0, "discarded": 0, "open": 1}
    assert [r["order"]["id"] for r in client.get("/api/orders/history?date=2026-01-01").json()] == ["o3"]


def test_confirm_empty_and_missing(client):
    assert client.post("/api/orders/nope/confirm").status_code == 404
    say(client, "bhaiya")  # nothing orderable
    assert client.post("/api/orders/o1/confirm").status_code == 409


def test_no_bill_while_a_line_is_doubtful(client):
    order = say(client, "do paneer tikka aur ek chai")
    assert order["total"] == 20  # the off-menu line costs nothing
    for action in ("confirm", "paid"):
        r = client.post(f"/api/orders/o1/{action}")
        assert r.status_code == 409 and "paneer tikka" in r.json()["detail"]
    tikka = next(l for l in order["lines"] if l["name"] == "paneer tikka")
    client.patch(f"/api/orders/o1/lines/{tikka['id']}", json={"remove": True})
    assert client.post("/api/orders/o1/confirm").status_code == 200


def test_accept_suggestion_counts_as_edit(client):
    order = say(client, "do samoosaa")
    line = order["lines"][0]
    assert line["needs_review"] and line["suggestion"] == "Samosa" and line["menu_item_id"] is None
    assert line["line_total"] == 0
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


def test_removed_line_id_is_never_reused(client):
    order = say(client, "ek chai aur ek samosa")
    assert [l["id"] for l in order["lines"]] == ["l1", "l2"]
    client.patch("/api/orders/o1/lines/l2", json={"remove": True})
    order = say(client, "ek coke", "C1")
    assert [(l["id"], l["name"]) for l in order["lines"]] == [("l1", "Chai"), ("l3", "Coke")]


def test_move_and_merge_never_reuse_ids(client):
    say(client, "ek chai aur ek samosa")  # C1, o1: l1, l2
    say(client, "ek maggi")  # C2, o2: l1
    client.patch("/api/orders/o1/lines/l2", json={"remove": True})
    # Moving into o1 after its l2 was removed: the moved line is l3.
    orders = client.patch("/api/orders/o2/lines/l1", json={"move_to_customer": "C1"}).json()["orders"]
    assert [(l["id"], l["name"]) for l in orders[1]["lines"]] == [("l1", "Chai"), ("l3", "Maggi")]
    client.patch("/api/orders/o1/lines/l3", json={"remove": True})

    say(client, "ek coke", "C2")  # o2 had l1 (moved away): the new line is l2
    assert [l.id for l in counter.orders["o2"].lines] == ["l2"]
    _, target = client.post("/api/orders/merge", json={"from_order_id": "o2", "into_order_id": "o1"}).json()["orders"]
    assert [(l["id"], l["name"]) for l in target["lines"]] == [("l1", "Chai"), ("l4", "Coke")]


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


def test_gemini_reads_orders_when_its_key_is_set(client, monkeypatch):
    import app.counter as counter_mod
    from app.config import settings

    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    assert client.get("/api/settings").json()["reducer"] == {"backend": "gemini", "label": "Gemini"}
    calls = []

    async def gemini(lines, text, *rest):
        calls.append(text)
        from app.models import OrderLine
        return [OrderLine(id="l1", menu_item_id="chai", name="Chai", unit="cup", heard_as="chai",
                          quantity=2, confidence=0.95)], "english"

    monkeypatch.setattr(counter_mod, "reduce_llm", gemini)
    assert say(client, "do chai")["total"] == 40 and calls == ["do chai"]


@pytest.mark.parametrize("failure, rests", [
    (TimeoutError(), True),                                    # too slow
    (RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded"), True),  # over the limit
    (RuntimeError("Reducer returned no order (bad json)"), False),   # a one-off failure
])
def test_rules_take_over_when_gemini_is_slow_or_limited(client, monkeypatch, failure, rests):
    import app.counter as counter_mod
    from app.config import settings

    monkeypatch.setattr(settings, "gemini_api_key", "test-key")
    calls = []

    async def gemini(lines, text, *rest):
        calls.append(text)
        raise failure

    monkeypatch.setattr(counter_mod, "reduce_llm", gemini)
    assert say(client, "do chai")["total"] == 40          # the rules read the turn
    assert say(client, "ek samosa", "C1")["total"] == 55  # ...and the next one
    # After a timeout or limit, Gemini rests instead of being asked every turn.
    assert calls == (["do chai"] if rests else ["do chai", "ek samosa"])


# ---------------------------------------------------------------- customer voices


def _voice_for(customer_id):
    import numpy as np
    from app.pipeline.speakers import Voice
    v = Voice(key=f"v-{customer_id}", centroid=np.ones(4, dtype=np.float32) / 2, seconds=2.0, customer_id=customer_id)
    counter.router.voices.append(v)
    return v


@pytest.mark.parametrize("action", ["confirm", "discard"])
def test_voice_is_unhooked_once_order_is_settled(client, action):
    say(client, "do chai")  # C1, o1
    say(client, "ek samosa")  # C2, o2
    v1, v2 = _voice_for("C1"), _voice_for("C2")
    assert client.post(f"/api/orders/o1/{action}").status_code == 200
    # C1's print is kept to tell people apart, but no longer leads to C1.
    assert v1.customer_id is None and v1.retired
    assert v2.customer_id == "C2" and not v2.retired


def test_merged_away_customer_loses_their_voice(client):
    say(client, "do chai")
    say(client, "ek samosa")
    v1, v2 = _voice_for("C1"), _voice_for("C2")
    client.post("/api/orders/merge", json={"from_order_id": "o2", "into_order_id": "o1"})
    assert v1.customer_id == "C1" and v2.customer_id is None and v2.retired


def test_returning_voice_starts_a_new_customer():
    import numpy as np
    from app.pipeline.speakers import MAX_RETIRED, SpeakerRouter
    router = SpeakerRouter()
    a, b = np.eye(2, dtype=np.float32)
    va = router.assign(a, 2.0).voice
    vb = router.assign(b, 2.0).voice
    va.customer_id, vb.customer_id = "C1", "C2"
    router.retire_customer("C1")
    router.retire_customer("C2")
    again = router.assign(b, 2.0)
    assert again.voice is vb and not again.is_new  # still told apart from A...
    assert again.voice.customer_id is None          # ...but becomes a new customer
    router.forget(vb)                               # a cough must not drop a settled print
    assert vb in router.voices

    many = SpeakerRouter()  # only the most recent settled prints are kept
    for i in range(MAX_RETIRED + 3):
        v = many.assign(np.eye(64, dtype=np.float32)[i], 2.0).voice
        v.customer_id = f"X{i}"
        many.retire_customer(f"X{i}")
    assert len(many.voices) == MAX_RETIRED and all(v.retired for v in many.voices)


# ---------------------------------------------------------------- accounts


def test_everything_needs_a_login():
    c = TestClient(app)
    assert c.get("/api/health").status_code == 200  # public
    assert c.get("/api/orders").status_code == 401
    assert c.get("/api/menu").status_code == 401
    assert c.get("/api/auth/status").json()["user"] is None
    from starlette.websockets import WebSocketDisconnect
    with pytest.raises(WebSocketDisconnect) as closed, c.websocket_connect("/ws/counter") as ws:
        ws.receive_json()
    assert closed.value.code == 4401


def test_setup_only_once_and_wrong_password(client):
    assert client.post("/api/auth/setup", json={"username": "x2", "password": "another-pass"}).status_code == 409
    c = TestClient(app)
    assert c.post("/api/auth/login", json={"username": "owner", "password": "nope-nope"}).status_code == 401
    assert c.get("/api/orders").status_code == 401


def test_staff_runs_the_counter_but_cannot_change_setup(client):
    r = client.post("/api/users", json={"username": "ramu", "password": "short", "role": "staff"})
    assert r.status_code == 422  # password too short
    ramu = client.post("/api/users", json={"username": "ramu", "password": "ramu-kaka-1", "role": "staff"}).json()
    assert ramu["role"] == "staff" and "password" not in str(ramu)
    assert client.post("/api/users", json={"username": "RAMU", "password": "ramu-kaka-1"}).status_code == 409

    staff = log_in(TestClient(app), {"username": "ramu", "password": "ramu-kaka-1"})
    assert staff.get("/api/auth/status").json()["user"]["username"] == "ramu"
    assert staff.get("/api/menu").status_code == 200
    assert staff.put("/api/menu", json=staff.get("/api/menu").json()).status_code == 403
    assert staff.put("/api/shop", json={"upi_vpa": "", "shop_name": "X"}).status_code == 403
    assert staff.get("/api/users").status_code == 403
    assert staff.post("/api/reset").status_code == 403
    say(staff, "do chai")
    assert staff.post("/api/orders/o1/confirm").status_code == 200

    # The owner resets ramu's password: ramu's device is logged out.
    assert client.put(f"/api/users/{ramu['id']}/password", json={"password": "naya-password"}).status_code == 200
    assert staff.get("/api/orders").status_code == 401
    assert client.delete(f"/api/users/{ramu['id']}").status_code == 200
    me = client.get("/api/auth/status").json()["user"]
    assert client.delete(f"/api/users/{me['id']}").status_code == 409  # not yourself


def test_change_own_password_and_logout(client):
    bad = client.put("/api/auth/password", json={"current_password": "wrong", "new_password": "something-new"})
    assert bad.status_code == 403
    ok = client.put("/api/auth/password", json={"current_password": OWNER["password"], "new_password": "something-new"})
    assert ok.status_code == 200 and client.get("/api/orders").status_code == 200  # this device stays in
    client.put("/api/auth/password", json={"current_password": "something-new", "new_password": OWNER["password"]})
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/orders").status_code == 401


# ---------------------------------------------------------------- records


def test_every_order_is_recorded_with_who_settled_it(client):
    say(client, "do chai")      # o1: confirmed then paid
    say(client, "ek samosa")    # o2: discarded
    client.post("/api/orders/o1/confirm")
    client.post("/api/orders/o1/paid")
    client.post("/api/orders/o2/discard")
    history = client.get("/api/orders/history").json()
    by_id = {h["order"]["id"]: h for h in history}
    assert by_id["o1"]["order"]["status"] == "paid" and by_id["o1"]["paid_at"]
    assert [(e["status"], e["by"]) for e in by_id["o1"]["events"]] == [("confirmed", "owner"), ("paid", "owner")]
    assert by_id["o2"]["order"]["status"] == "discarded" and by_id["o2"]["events"][0]["by"] == "owner"
    assert len(client.get("/api/orders/history?status=paid").json()) == 1

    # After a counter reset the ids start again at o1, but the records keep both.
    client.post("/api/reset")
    say(client, "teen chai")
    client.post("/api/orders/o1/paid")
    assert client.get("/api/hisaab").json()["order_count"] == 2


def test_menu_and_shop_survive_a_restart(client):
    from app.menu import menu_store
    from app.shop import setup_store
    menu = client.get("/api/menu").json()
    menu["items"][0]["price"] = 25
    client.put("/api/menu", json=menu)
    client.put("/api/shop", json={"upi_vpa": "sharma@okaxis", "shop_name": "Sharma"})
    menu_store.reload(), setup_store.reload()  # as a restart would
    assert client.get("/api/menu").json()["items"][0]["price"] == 25
    assert client.get("/api/shop").json()["upi_vpa"] == "sharma@okaxis"
    menu["items"][0]["price"] = 20
    client.put("/api/menu", json=menu)
    client.put("/api/shop", json={"upi_vpa": "", "shop_name": "OrderSuno"})


def test_old_data_files_are_imported_once(tmp_path, monkeypatch):
    import json, sqlite3
    from app.config import settings
    from app.db import Database
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    (tmp_path / "shop.json").write_text(json.dumps({"upi_vpa": "old@okaxis", "shop_name": "Old"}))
    (tmp_path / "settings.json").write_text(json.dumps({"smart_mode": True}))
    (tmp_path / "menu.json").write_text(json.dumps({"items": [{"id": "chai", "name": "Chai", "price": 12, "unit": "cup"}]}))
    old = sqlite3.connect(tmp_path / "hisaab.db")
    old.execute("CREATE TABLE paid (order_id TEXT PRIMARY KEY, day TEXT, paid_at TEXT, total REAL, edited INTEGER, body TEXT)")
    body = {"id": "o1", "customer_id": "C1", "color": "marigold", "total": 24, "status": "paid", "lines": []}
    old.execute("INSERT INTO paid VALUES ('o1', '2026-01-02', '2026-01-02T10:00:00', 24, 0, ?)", (json.dumps(body),))
    old.commit(), old.close()

    fresh = Database()
    assert fresh.get_setting("shop")["upi_vpa"] == "old@okaxis"
    assert fresh.get_setting("smart_mode") is True
    assert fresh.one("SELECT price FROM menu_items")["price"] == 12
    assert fresh.one("SELECT total, day FROM orders")["day"] == "2026-01-02"
    fresh.close()


# ---------------------------------------------------------------- telling voices apart


def _unit(*xs):
    import numpy as np
    v = np.array(xs, dtype=np.float32)
    return v / np.linalg.norm(v)


def test_weak_match_joins_but_does_not_blend_the_print():
    from app.pipeline.speakers import SpeakerRouter
    router = SpeakerRouter()
    a = router.assign(_unit(1, 0, 0), 2.0).voice
    before = a.centroid.copy()
    m = router.assign(_unit(0.55, 0.835, 0), 2.0)   # similarity 0.55: above 0.5, below 0.6
    assert m.voice is a and (a.centroid == before).all()  # joined, print untouched
    m = router.assign(_unit(0.8, 0.6, 0), 2.0)      # 0.8: solid, the print learns
    assert m.voice is a and not (a.centroid == before).all()


def test_quiet_customer_needs_a_closer_match(monkeypatch):
    import app.pipeline.speakers as sp
    router = sp.SpeakerRouter()
    a = router.assign(_unit(1, 0, 0), 2.0).voice
    a.customer_id = "C1"
    a.last_heard -= sp.IDLE_AFTER_S + 1              # silent for over two minutes
    m = router.assign(_unit(0.35, 0.937, 0), 2.0)    # 0.35 would join an active customer...
    assert m.is_new and m.voice is not a             # ...but not one who's been quiet (needs 0.40)
    m = router.assign(_unit(0.9, 0, 0.436), 2.0)     # a clear match still does
    assert m.voice is a


def test_short_turn_only_joins_a_voice_like_it():
    from app.pipeline.speakers import SpeakerRouter
    router = SpeakerRouter()
    a = router.assign(_unit(1, 0, 0), 2.0).voice
    assert router.assign(_unit(0.4, 0.917, 0), 0.5).voice is a   # short, 0.4: joins
    m = router.assign(_unit(0.1, 0.995, 0), 0.5)                 # short, 0.1: someone else
    assert m.is_new and m.voice is not a


# ---------------------------------------------------------------- welcome flow and menu presets


def test_welcome_shows_once_for_a_new_shop(client):
    from app.db import db
    db.set_setting("welcomed", False)
    assert client.get("/api/auth/status").json()["welcome"] is True  # owner, no orders yet
    assert client.post("/api/welcome/done").status_code == 200
    assert client.get("/api/auth/status").json()["welcome"] is False
    db.set_setting("welcomed", False)
    say(client, "do chai")                                            # a shop that has taken orders...
    assert client.get("/api/auth/status").json()["welcome"] is False  # ...is not new


def test_menu_presets_list_and_apply(client):
    presets = {p["id"]: p for p in client.get("/api/menu/presets").json()}
    assert set(presets) == {"chai-stall", "dhaba", "south-indian", "chaat"}
    assert presets["south-indian"]["sample"][:2] == ["Idli", "Masala dosa"]
    assert client.post("/api/menu/presets/nope").status_code == 404
    try:
        menu = client.post("/api/menu/presets/south-indian").json()
        assert menu["items"][0]["name"] == "Idli"
        order = say(client, "do masala dosa aur ek filter coffee")
        assert {l["name"]: l["quantity"] for l in order["lines"]} == {"Masala dosa": 2, "Filter coffee": 1}
        assert order["total"] == 2 * 70 + 25
    finally:
        client.post("/api/menu/presets/chai-stall")


@pytest.mark.parametrize("preset, text, expected", [
    ("dhaba", "do butter naan aur ek dal makhani", {"Butter naan": 2, "Dal makhani": 1}),
    ("dhaba", "दो रोटी और एक लस्सी", {"Tandoori roti": 2, "Lassi": 1}),
    ("chaat", "ek pani puri aur do vada pav", {"Pani puri": 1, "Vada pav": 2}),
    ("chaat", "do golgappe aur ek pav bhaji", {"Pani puri": 2, "Pav bhaji": 1}),
    ("south-indian", "teen idli aur do vada", {"Idli": 3, "Medu vada": 2}),
])
def test_orders_read_against_each_preset(preset, text, expected):
    from app.menu_presets import preset_menu
    from app.reducer.rules import reduce_rules
    lines = reduce_rules([], text, [], preset_menu(preset), 1.0, None)
    assert {l.name: l.quantity for l in lines if l.menu_item_id} == expected
    assert all(not l.modifiers for l in lines)  # "butter naan" is a dish, not naan with butter


# ---------------------------------------------------------------- online preview: one counter per visitor


@pytest.fixture()
def preview(monkeypatch):
    from app.config import settings
    monkeypatch.setattr(settings, "multi_counter", True)
    monkeypatch.setattr(settings, "cloud_only", True)
    return TestClient(app)


def _as(client, visitor):
    return lambda method, path, **kw: client.request(method, path, headers={"x-counter-id": visitor}, **kw)


def test_preview_needs_no_login_and_keeps_visitors_apart(preview):
    a, b = _as(preview, "visitor-aaaa-1111"), _as(preview, "visitor-bbbb-2222")
    status = a("GET", "/api/auth/status").json()
    assert status["user"]["role"] == "owner" and status["welcome"] is True   # no login, straight to the welcome
    assert status["preview"]["repo_url"].startswith("https://github.com/")

    order = a("POST", "/api/simulate/utterance", json={"text": "do chai"}).json()["order"]
    assert order["customer_id"] == "C1" and order["total"] == 40
    assert [o["customer_id"] for o in a("GET", "/api/orders").json()] == ["C1"]
    assert b("GET", "/api/orders").json() == []                               # B never sees A's slip
    assert b("GET", "/api/orders/history").json() == []
    assert b("GET", "/api/auth/status").json()["welcome"] is True             # B's shop is still new

    assert a("POST", "/api/menu/presets/south-indian").status_code == 200     # A's menu changes...
    assert b("GET", "/api/menu").json()["items"][0]["name"] == "Chai"         # ...B's doesn't
    a("PUT", "/api/shop", json={"upi_vpa": "visitora@okaxis", "shop_name": "A"})
    assert b("GET", "/api/shop").json()["upi_vpa"] == ""


def test_preview_socket_joins_the_visitors_own_counter(preview):
    a = _as(preview, "visitor-cccc-3333")
    a("POST", "/api/simulate/utterance", json={"text": "ek samosa"})
    with preview.websocket_connect("/ws/counter?counter=visitor-cccc-3333") as ws:
        events = [ws.receive_json() for _ in range(2)]
    assert any(e["type"] == "order.updated" and e["order"]["lines"][0]["name"] == "Samosa" for e in events)
    with preview.websocket_connect("/ws/counter?counter=visitor-dddd-4444") as ws:
        ws.send_json({"type": "control", "action": "pause"})                  # someone else's counter: empty
    assert _as(preview, "visitor-dddd-4444")("GET", "/api/orders").json() == []


def test_shop_install_ignores_counter_ids(client):
    say(client, "do chai")
    other = client.get("/api/orders", headers={"x-counter-id": "visitor-eeee-5555"}).json()
    assert [o["customer_id"] for o in other] == ["C1"]  # one counter: the header means nothing here


def test_preview_requests_without_an_id_are_not_kept(preview):
    from app import visitors
    before = visitors.count()
    for _ in range(5):
        preview.get("/api/health")
        preview.get("/api/orders")              # no counter id: a throwaway counter
    assert visitors.count() == before


def test_same_voice_through_a_speaker_still_joins():
    """Recording111011: the "parathe aur coffee" customer's second sentence scored
    only 0.33 against their first when played through a speaker into the mic
    (next best 0.05). It must join them, not open a second slip."""
    from app.pipeline.speakers import SpeakerRouter
    router = SpeakerRouter()
    a = router.assign(_unit(1, 0, 0, 0), 3.1).voice                    # "teen samose aur teen chai"
    b = router.assign(_unit(0.27, 0.963, 0, 0), 2.3)                   # "do parathe": 0.27, someone new
    assert b.is_new
    b = b.voice
    c = router.assign(_unit(0.19, 0.0, 0.982, 0), 3.9)                 # "fried rice": 0.19, someone new
    assert c.is_new
    later = (0.33 * b.centroid + 0.944 * _unit(0, 0, 0, 1))            # 0.33 to B, ~0.1 to the rest
    m = router.assign(later / (later @ later) ** 0.5, 2.4)             # "ek coffee cheeni ke bagair"
    assert m.voice is b and not m.is_new


def test_too_close_to_call_starts_a_new_voice():
    from app.pipeline.speakers import SpeakerRouter
    router = SpeakerRouter()
    a = router.assign(_unit(1, 0, 0), 3.0).voice
    b = router.assign(_unit(0, 1, 0), 3.0).voice
    m = router.assign(_unit(0.45, 0.42, 0.79), 3.0)   # 0.45 to A, 0.42 to B: nearly tied
    assert m.is_new and m.voice not in (a, b)
    assert "too close to call" in m.reason
