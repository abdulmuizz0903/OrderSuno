"""OrderSuno backend: FastAPI, REST under /api, live audio on /ws/counter.

Run locally:  uvicorn app.main:app --reload --port 8000   (from server/)
"""

from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from typing import Annotated

import numpy as np
from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel

from . import config
from .asr.whisper_local import whisper
from .config import component_status, missing_keys, settings, smart_on, use_smart_tts
from .counter import Counter, OrderError, counter, counters
from .models import Menu, PerUnitModifier
from .pipeline.audio import dbfs, decode_any
from .pipeline.models import ensure_files, models
from .pipeline.session import AudioSession, run_clip
from .shop import Shop, setup_store
from .tts import synthesize

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("ordersuno")


def _warm_cloud_clients() -> None:
    if settings.sarvam_api_key:
        from .asr.sarvam import _get_client as sarvam_client

        sarvam_client()
    if settings.gemini_api_key:
        from google.genai import _transformers, errors, types  # noqa: F401  (first import is the slow part)

        from .reducer.llm import LlmOrder
        from .reducer.llm import _get_client as gemini_client

        gemini_client()
        _transformers.t_schema(None, LlmOrder)  # builds the JSON schema once


@asynccontextmanager
async def lifespan(_: FastAPI):
    async def warm_up() -> None:
        # Fetch and load local models in the background, so the first turn
        # is fast and the app still starts instantly (even offline).
        try:
            await asyncio.to_thread(ensure_files)
            await asyncio.to_thread(models.embedder)
            if not settings.cloud_only:
                await asyncio.to_thread(whisper.load)
        except Exception:
            log.exception("Warm-up failed; models will retry on first use")
        # Load the cloud SDKs and build their clients now, not on the first
        # customer's sentence: on a fraction of a CPU that alone takes seconds.
        try:
            await asyncio.to_thread(_warm_cloud_clients)
        except Exception:
            log.exception("Cloud client warm-up failed; they'll be created on first use")

    saved_voice = setup_store.load_voice()
    if saved_voice is not None:
        counter.router.enroll_operator(saved_voice)
        log.info("Operator voice restored")
    tasks = [asyncio.create_task(warm_up()), asyncio.create_task(counters.watch_stale())]
    yield
    for task in tasks:
        task.cancel()


app = FastAPI(title="OrderSuno", version="1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


def current_counter(request: Request) -> Counter:
    """The caller's counter: their own on the public demo (X-Counter-Id), else the shop's."""
    return counters.get(request.headers.get("x-counter-id") or request.query_params.get("counter"))


Here = Annotated[Counter, Depends(current_counter)]


@app.exception_handler(OrderError)
async def order_error(_: Request, exc: OrderError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.message})


# ---------------------------------------------------------------- status and mode


@app.get("/api/health")
async def health():
    if settings.cloud_only:
        return {"ok": True, "cloud_only": True, "whisper_ready": False, "whisper_error": None, **models.status()}
    return {"ok": True, "whisper_ready": whisper.ready, "whisper_error": whisper.error, **models.status()}


def _settings_body(c: Counter) -> dict:
    missing = missing_keys()
    return {
        "smart_mode": smart_on(),
        "cloud_only": settings.cloud_only,  # the online demo: smart mode is always on
        "missing_keys": missing,
        # One line the UI can show as is, e.g. "Smart mode: GEMINI_API_KEY not set".
        "message": f"Smart mode: {', '.join(missing)} not set" if missing else None,
        "components": component_status(),
        "whisper_ready": whisper.ready,
        "shop": c.setup.shop.model_dump(),
    }


@app.get("/api/settings")
async def get_settings(c: Here):
    return _settings_body(c)


class SettingsPatch(BaseModel):
    smart_mode: bool


@app.put("/api/settings")
async def put_settings(body: SettingsPatch, c: Here):
    if not settings.cloud_only:  # the online demo has no basic mode to switch to
        settings.smart_mode = body.smart_mode
    body_out = _settings_body(c)
    if body_out["message"]:
        await c.hub.error(f"{body_out['message']}. Using basic mode for those parts.")
    return body_out


# ---------------------------------------------------------------- menu


@app.get("/api/menu")
async def get_menu(c: Here) -> Menu:
    return c.menu_store.menu


@app.put("/api/menu")
async def put_menu(menu: Menu, c: Here) -> Menu:
    try:
        return c.menu_store.replace(menu)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


# ---------------------------------------------------------------- operator voice


@app.post("/api/operator/enroll")
async def enroll_operator(request: Request, c: Here, file: UploadFile | None = File(None)):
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
    c.router.enroll_operator(embedding)
    c.setup.save_voice(embedding)
    return {"enrolled": True, "seconds": round(seconds, 1)}


@app.delete("/api/operator/enroll")
async def forget_operator(c: Here):
    c.router.operator = None
    c.setup.save_voice(None)
    return {"enrolled": False}


@app.get("/api/operator")
async def operator_status(c: Here):
    return {"enrolled": c.router.operator is not None}


# ---------------------------------------------------------------- shop (bill and UPI QR)


@app.get("/api/shop")
async def get_shop(c: Here) -> Shop:
    return c.setup.shop


@app.put("/api/shop")
async def put_shop(shop: Shop, c: Here) -> Shop:
    """The UPI ID the bill's QR pays and the name shown in the customer's UPI app."""
    return c.setup.save_shop(shop)


# ---------------------------------------------------------------- orders


@app.get("/api/orders")
async def list_orders(c: Here):
    return list(c.orders.values())


@app.post("/api/orders/{order_id}/confirm")
async def confirm(order_id: str, c: Here):
    order, text = await c.confirm(order_id)
    return {"order": order, "read_back": {"text": text, "language": order.language}}


@app.post("/api/orders/{order_id}/paid")
async def paid(order_id: str, c: Here):
    return {"order": await c.paid(order_id)}


@app.post("/api/orders/{order_id}/discard")
async def discard(order_id: str, c: Here):
    return {"order": await c.discard(order_id)}


@app.post("/api/orders/{order_id}/keep")
async def keep(order_id: str, c: Here):
    return {"order": await c.keep(order_id)}


class LinePatch(BaseModel):
    quantity: float | None = None
    menu_item_id: str | None = None
    accept_suggestion: bool = False
    modifiers: list[str] | None = None
    per_unit_modifiers: list[PerUnitModifier] | None = None
    move_to_customer: str | None = None
    remove: bool = False


@app.patch("/api/orders/{order_id}/lines/{line_id}")
async def patch_line(order_id: str, line_id: str, body: LinePatch, c: Here):
    orders = await c.patch_line(order_id, line_id, body.model_dump(exclude_unset=True))
    return {"orders": orders}


class MergeBody(BaseModel):
    from_order_id: str
    into_order_id: str


@app.post("/api/orders/merge")
async def merge(body: MergeBody, c: Here):
    return {"orders": await c.merge(body.from_order_id, body.into_order_id)}


@app.post("/api/reset")
async def reset(c: Here, clear_hisaab: bool = False):
    """Fresh counter for the next demo run (operator voice and menu are kept)."""
    await c.reset()
    if clear_hisaab:
        c.book.clear()
    return {"ok": True}


# ---------------------------------------------------------------- hisaab and read-back


@app.get("/api/hisaab")
async def get_hisaab(c: Here, date: str | None = Query(None, description="YYYY-MM-DD, default today")):
    return c.book.day(date)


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
async def simulate_utterance(body: UtteranceBody, c: Here):
    """Type what a customer said; it runs through the same reducer as live speech."""
    customer_id = body.customer_id
    if customer_id and customer_id not in c.customers:
        raise HTTPException(404, f"No customer {customer_id}")
    if not customer_id:
        customer_id = await c.new_customer()
    async with c.lock_for(f"sim-{customer_id}"):
        await c.hub.broadcast({"type": "transcript.partial", "customer_id": customer_id,
                                     "turn_id": c.next_turn_id(), "text": body.text,
                                     "language": "hinglish"})
        order, llm_ms, used = await c.apply_utterance(customer_id, body.text)
    return {"order": order, "reducer": used, "llm_ms": llm_ms}


class OperatorBody(BaseModel):
    text: str


@app.post("/api/simulate/operator")
async def simulate_operator(body: OperatorBody, c: Here):
    await c.operator_said(body.text)
    return {"ok": True}


@app.post("/api/simulate/clip")
async def simulate_clip(c: Here, file: UploadFile = File(...), realtime: bool = False, wait: bool = False):
    """Run a recorded clip through the full audio pipeline, as if it came from the mic."""
    data = await file.read()
    try:
        samples = await asyncio.to_thread(decode_any, data)
    except Exception as exc:
        raise HTTPException(422, f"Could not read that audio: {exc}") from exc
    job = run_clip(c, samples, realtime=realtime)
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
async def save_replay(body: ReplayBody, c: Here):
    """Save every event since the last reset as [{at, event}], the format the
    frontend's mock server already plays."""
    return {"name": c.save_replay(body.name), "events": len(c.hub.recording)}


# ---------------------------------------------------------------- live socket


@app.websocket("/ws/counter")
async def counter_socket(ws: WebSocket):
    await ws.accept()
    counter = counters.get(ws.query_params.get("counter"))  # this browser's counter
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


# ---------------------------------------------------------------- the app itself (one-container builds)
# On Render there's no nginx: this server also serves the built frontend.
# Registered last, so /api and /ws always win.

if settings.static_dir and (settings.static_dir / "index.html").is_file():
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    _static = settings.static_dir.resolve()
    app.mount("/assets", StaticFiles(directory=_static / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def frontend(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "No such API endpoint")
        file = (_static / path).resolve()
        if path and file.is_file() and file.is_relative_to(_static):
            return FileResponse(file)  # favicon, manifest, icons
        return FileResponse(_static / "index.html")  # the app; it has one screen
