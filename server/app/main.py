"""OrderSuno backend: FastAPI, REST under /api, live audio on /ws/counter.

Run locally:  uvicorn app.main:app --reload --port 8000   (from server/)
"""

from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager

import numpy as np
from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from . import config
from .asr.whisper_local import whisper
from .config import component_status, missing_keys, settings, use_smart_tts
from .counter import OrderError, counter
from .hisaab import hisaab
from .menu import menu_store
from .models import Menu, PerUnitModifier
from .pipeline.audio import dbfs, decode_any
from .pipeline.models import ensure_files, models
from .pipeline.session import AudioSession, run_clip
from .shop import Shop, setup_store
from .tts import synthesize

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("ordersuno")


@asynccontextmanager
async def lifespan(_: FastAPI):
    async def warm_up() -> None:
        # Fetch and load local models in the background, so the first turn
        # is fast and the app still starts instantly (even offline).
        try:
            await asyncio.to_thread(ensure_files)
            await asyncio.to_thread(models.embedder)
            await asyncio.to_thread(whisper.load)
        except Exception:
            log.exception("Warm-up failed; models will retry on first use")

    saved_voice = setup_store.load_voice()
    if saved_voice is not None:
        counter.router.enroll_operator(saved_voice)
        log.info("Operator voice restored")
    tasks = [asyncio.create_task(warm_up()), asyncio.create_task(counter.watch_stale())]
    yield
    for task in tasks:
        task.cancel()


app = FastAPI(title="OrderSuno", version="1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.exception_handler(OrderError)
async def order_error(_: Request, exc: OrderError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.message})


# ---------------------------------------------------------------- status and mode


@app.get("/api/health")
async def health():
    return {"ok": True, "whisper_ready": whisper.ready, "whisper_error": whisper.error, **models.status()}


def _settings_body() -> dict:
    missing = missing_keys()
    return {
        "smart_mode": settings.smart_mode,
        "missing_keys": missing,
        # One line the UI can show as is, e.g. "Smart mode: GEMINI_API_KEY not set".
        "message": f"Smart mode: {', '.join(missing)} not set" if missing else None,
        "components": component_status(),
        "whisper_ready": whisper.ready,
        "shop": setup_store.shop.model_dump(),
    }


@app.get("/api/settings")
async def get_settings():
    return _settings_body()


class SettingsPatch(BaseModel):
    smart_mode: bool


@app.put("/api/settings")
async def put_settings(body: SettingsPatch):
    settings.smart_mode = body.smart_mode
    body_out = _settings_body()
    if body_out["message"]:
        await counter.hub.error(f"{body_out['message']}. Using basic mode for those parts.")
    return body_out


# ---------------------------------------------------------------- menu


@app.get("/api/menu")
async def get_menu() -> Menu:
    return menu_store.menu


@app.put("/api/menu")
async def put_menu(menu: Menu) -> Menu:
    try:
        return menu_store.replace(menu)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


# ---------------------------------------------------------------- operator voice


@app.post("/api/operator/enroll")
async def enroll_operator(request: Request, file: UploadFile | None = File(None)):
    """10 s of the operator's voice: multipart `file` (any format) or a raw PCM16 body."""
    data = await file.read() if file else await request.body()
    if not data:
        raise HTTPException(422, "Send the recording as a file or as raw PCM16 16 kHz mono")
    try:
        samples = await asyncio.to_thread(decode_any, data)
    except Exception as exc:
        raise HTTPException(422, f"Could not read that audio: {exc}") from exc
    # Keep only the frames with a voice in them, so silence doesn't blur the voice print.
    frame = 320  # 20 ms
    voiced = [samples[i:i + frame] for i in range(0, len(samples) - frame + 1, frame)
              if dbfs(samples[i:i + frame]) > -45]
    seconds = len(voiced) * frame / 16000
    if seconds < 3:
        raise HTTPException(422, f"Heard only {seconds:.1f} s of speech. Speak clearly for about 10 s.")
    speech = np.concatenate(voiced)
    embedding = await asyncio.to_thread(models.embedder().embed, speech)
    counter.router.enroll_operator(embedding)
    setup_store.save_voice(embedding)
    return {"enrolled": True, "seconds": round(seconds, 1)}


@app.delete("/api/operator/enroll")
async def forget_operator():
    counter.router.operator = None
    setup_store.save_voice(None)
    return {"enrolled": False}


@app.get("/api/operator")
async def operator_status():
    return {"enrolled": counter.router.operator is not None}


# ---------------------------------------------------------------- shop (bill and UPI QR)


@app.get("/api/shop")
async def get_shop() -> Shop:
    return setup_store.shop


@app.put("/api/shop")
async def put_shop(shop: Shop) -> Shop:
    """The UPI ID the bill's QR pays and the name shown in the customer's UPI app."""
    return setup_store.save_shop(shop)


# ---------------------------------------------------------------- orders


@app.get("/api/orders")
async def list_orders():
    return list(counter.orders.values())


@app.post("/api/orders/{order_id}/confirm")
async def confirm(order_id: str):
    order, text = await counter.confirm(order_id)
    return {"order": order, "read_back": {"text": text, "language": order.language}}


@app.post("/api/orders/{order_id}/paid")
async def paid(order_id: str):
    return {"order": await counter.paid(order_id)}


@app.post("/api/orders/{order_id}/discard")
async def discard(order_id: str):
    return {"order": await counter.discard(order_id)}


@app.post("/api/orders/{order_id}/keep")
async def keep(order_id: str):
    return {"order": await counter.keep(order_id)}


class LinePatch(BaseModel):
    quantity: float | None = None
    menu_item_id: str | None = None
    accept_suggestion: bool = False
    modifiers: list[str] | None = None
    per_unit_modifiers: list[PerUnitModifier] | None = None
    move_to_customer: str | None = None
    remove: bool = False


@app.patch("/api/orders/{order_id}/lines/{line_id}")
async def patch_line(order_id: str, line_id: str, body: LinePatch):
    orders = await counter.patch_line(order_id, line_id, body.model_dump(exclude_unset=True))
    return {"orders": orders}


class MergeBody(BaseModel):
    from_order_id: str
    into_order_id: str


@app.post("/api/orders/merge")
async def merge(body: MergeBody):
    return {"orders": await counter.merge(body.from_order_id, body.into_order_id)}


@app.post("/api/reset")
async def reset(clear_hisaab: bool = False):
    """Fresh counter for the next demo run (operator voice and menu are kept)."""
    await counter.reset()
    if clear_hisaab:
        hisaab.clear()
    return {"ok": True}


# ---------------------------------------------------------------- hisaab and read-back


@app.get("/api/hisaab")
async def get_hisaab(date: str | None = Query(None, description="YYYY-MM-DD, default today")):
    return hisaab.day(date)


class TtsBody(BaseModel):
    text: str
    language: str = "hinglish"


@app.post("/api/tts")
async def tts(body: TtsBody):
    """Read-back audio (MP3) from Sarvam Bulbul. In basic mode: 503 and the
    browser speaks the text itself with speechSynthesis."""
    if not use_smart_tts():
        reason = "SARVAM_API_KEY not set" if not settings.sarvam_api_key else "Smart mode is off"
        return JSONResponse(status_code=503, content={"detail": reason, "fallback": "browser"})
    try:
        audio = await synthesize(body.text, body.language)
    except Exception as exc:
        log.exception("Bulbul failed")
        return JSONResponse(status_code=502, content={"detail": f"Read-back voice failed: {exc}",
                                                      "fallback": "browser"})
    return Response(content=audio, media_type="audio/mpeg")


# ---------------------------------------------------------------- simulate (demo panel, tests)


class UtteranceBody(BaseModel):
    text: str
    customer_id: str | None = None  # omit to start a new customer


@app.post("/api/simulate/utterance")
async def simulate_utterance(body: UtteranceBody):
    """Type what a customer said; it runs through the same reducer as live speech."""
    customer_id = body.customer_id
    if customer_id and customer_id not in counter.customers:
        raise HTTPException(404, f"No customer {customer_id}")
    if not customer_id:
        customer_id = await counter.new_customer()
    async with counter.lock_for(f"sim-{customer_id}"):
        await counter.hub.broadcast({"type": "transcript.partial", "customer_id": customer_id,
                                     "turn_id": counter.next_turn_id(), "text": body.text,
                                     "language": "hinglish"})
        order, llm_ms, used = await counter.apply_utterance(customer_id, body.text)
    return {"order": order, "reducer": used, "llm_ms": llm_ms}


class OperatorBody(BaseModel):
    text: str


@app.post("/api/simulate/operator")
async def simulate_operator(body: OperatorBody):
    await counter.operator_said(body.text)
    return {"ok": True}


@app.post("/api/simulate/clip")
async def simulate_clip(file: UploadFile = File(...), realtime: bool = False, wait: bool = False):
    """Run a recorded clip through the full audio pipeline, as if it came from the mic."""
    data = await file.read()
    try:
        samples = await asyncio.to_thread(decode_any, data)
    except Exception as exc:
        raise HTTPException(422, f"Could not read that audio: {exc}") from exc
    job = run_clip(counter, samples, realtime=realtime)
    if wait:
        await job
    else:
        asyncio.create_task(job)
    return {"seconds": round(len(samples) / 16000, 1), "done": wait}


# ---------------------------------------------------------------- replays


@app.get("/api/replays")
async def list_replays():
    folder = settings.replay_dir
    return sorted(p.stem for p in folder.glob("*.json")) if folder.exists() else []


@app.get("/api/replays/{name}")
async def get_replay(name: str):
    path = settings.replay_dir / f"{name}.json"
    if not path.resolve().is_relative_to(settings.replay_dir.resolve()) or not path.exists():
        raise HTTPException(404, f"No replay {name}")
    return json.loads(path.read_text(encoding="utf-8"))


class ReplayBody(BaseModel):
    name: str | None = None


@app.post("/api/replays")
async def save_replay(body: ReplayBody):
    """Save every event since the last reset as [{at, event}], the format the
    frontend's mock server already plays."""
    return {"name": counter.save_replay(body.name), "events": len(counter.hub.recording)}


# ---------------------------------------------------------------- live socket


@app.websocket("/ws/counter")
async def counter_socket(ws: WebSocket):
    await ws.accept()
    for event in counter.snapshot():
        await ws.send_json(event)
    counter.hub.clients.add(ws)
    session = AudioSession(counter)
    try:
        while True:
            message = await ws.receive()
            if message["type"] == "websocket.disconnect":
                break
            if message.get("bytes") is not None:
                session.feed_pcm16(message["bytes"])
            elif message.get("text"):
                try:
                    kind = json.loads(message["text"]).get("type")
                except (ValueError, AttributeError):
                    continue
                if kind == "pause":
                    session.pause()
                elif kind == "resume":
                    session.resume()
    except WebSocketDisconnect:
        pass
    finally:
        counter.hub.clients.discard(ws)
        session.close()


__all__ = ["app", "config"]
