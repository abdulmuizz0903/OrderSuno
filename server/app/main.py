"""OrderSuno backend: FastAPI, REST under /api, live audio on /ws/counter.

Run it:  python run.py   (from the repo root; sets up, builds the web app, starts on :8000)
"""

from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager

import numpy as np
from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, Response, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from . import config
from .asr.whisper_local import whisper
from .auth import COOKIE, SESSION_DAYS, Credentials, NewUser, User, accounts, current_user, require_owner, token_from
from . import visitors
from .config import component_status, missing_keys, reducer_label, settings, use_smart_tts
from .counter import OrderError, counter
from .db import orders_db
from .hisaab import hisaab
from .menu import menu_store
from .menu_presets import preset_list, preset_menu
from .models import Menu, PerUnitModifier
from .pipeline.audio import dbfs, decode_any
from .pipeline.models import ensure_files, models
from .pipeline.session import AudioSession, run_clip
from .reducer.rules import detect_language
from .shop import Shop, setup_store
from .tts import synthesize

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("ordersuno")


def _log_speaker_matches() -> None:
    """Every "who spoke" decision, with its similarity scores, to DATA_DIR/speakers.log.
    Numbers only, never audio: what we tune the voice thresholds from."""
    from logging.handlers import RotatingFileHandler

    speakers = logging.getLogger("ordersuno.speakers")
    if speakers.handlers:
        return
    try:
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(settings.data_dir / "speakers.log", maxBytes=1_000_000,
                                      backupCount=2, encoding="utf-8")
    except OSError:
        log.exception("Could not open speakers.log")
        return
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    speakers.addHandler(handler)
    speakers.setLevel(logging.INFO)


def _warm_cloud_clients() -> None:
    """Load the cloud SDKs and build their clients at boot, not on the first
    customer's sentence: on a fraction of a CPU that alone takes seconds."""
    if settings.sarvam_api_key:
        from .asr.sarvam import _get_client as sarvam_client

        sarvam_client()
    if settings.gemini_api_key:
        from .reducer.llm import _get_client as gemini_client

        gemini_client()


@asynccontextmanager
async def lifespan(_: FastAPI):
    async def warm_up() -> None:
        # Fetch and load local models in the background, so the first turn
        # is fast and the app still starts instantly (even offline).
        try:
            await asyncio.to_thread(ensure_files)
            await asyncio.to_thread(models.embedder)
            if not settings.cloud_only:  # the online preview has no local Whisper
                await asyncio.to_thread(whisper.load)
        except Exception:
            log.exception("Warm-up failed; models will retry on first use")
        try:
            await asyncio.to_thread(_warm_cloud_clients)
        except Exception:
            log.exception("Cloud client warm-up failed; they'll be made on first use")

    _log_speaker_matches()
    try:
        accounts.seed_owner_from_env()
    except Exception:
        log.exception("Could not make the owner account from OWNER_USERNAME / OWNER_PASSWORD")
    saved_voice = setup_store.load_voice()
    if saved_voice is not None:
        counter.router.enroll_operator(saved_voice)
        log.info("Operator voice restored")
    stale = visitors.watch_stale() if settings.multi_counter else counter.watch_stale()
    tasks = [asyncio.create_task(warm_up()), asyncio.create_task(stale)]
    yield
    for task in tasks:
        task.cancel()


app = FastAPI(title="OrderSuno", version="1.0", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


# Everything under /api needs a login, except these.
PUBLIC = {"/api/health", "/api/auth/status", "/api/auth/login", "/api/auth/setup", "/api/auth/logout"}


@app.middleware("http")
async def require_login(request: Request, call_next):
    path = request.url.path
    if path.startswith("/api/") and path not in PUBLIC and request.method != "OPTIONS":
        user = accounts.user_for_token(token_from(request))
        if user is None:
            return JSONResponse(status_code=401, content={"detail": "Log in first"})
        request.state.user = user
    return await call_next(request)


# The online preview: every request works on the caller's own counter.
# Registered after require_login, so it runs first (outermost).
@app.middleware("http")
async def own_counter(request: Request, call_next):
    if not settings.multi_counter or not request.url.path.startswith("/api/"):
        return await call_next(request)
    visitor = visitors.get(request.headers.get("x-counter-id") or request.query_params.get("counter"))
    with visitors.use(visitor):
        return await call_next(request)


@app.exception_handler(OrderError)
async def order_error(_: Request, exc: OrderError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.message})


# ---------------------------------------------------------------- accounts


def _start_session(request: Request, response: Response, user: User) -> dict:
    token = accounts.start_session(user)
    https = request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"
    response.set_cookie(COOKIE, token, max_age=SESSION_DAYS * 86400, httponly=True, samesite="lax",
                        secure=https, path="/")
    return {"user": user}


@app.get("/api/auth/status")
async def auth_status(request: Request):
    """Public. Who is logged in on this device (or null), whether the shop has no
    accounts yet, and whether this owner should see the welcome flow."""
    user = accounts.user_for_token(token_from(request))
    return {"needs_setup": accounts.needs_setup(), "user": user,
            "welcome": bool(user and user.role == "owner" and _shop_is_new()),
            # The online preview: the screen shows its "limited preview" note.
            "preview": {"repo_url": settings.repo_url} if settings.multi_counter or settings.cloud_only else None}


def _shop_is_new() -> bool:
    """A shop that hasn't finished (or skipped) the welcome flow and has never taken an order."""
    from .db import db
    try:
        return not db.get_setting("welcomed", False) and db.one("SELECT 1 FROM orders LIMIT 1") is None
    except Exception:  # the welcome is a nicety; never block the counter over it
        log.exception("Could not check whether the shop is new")
        return False


@app.post("/api/welcome/done", dependencies=[Depends(require_owner)])
async def welcome_done():
    """The owner finished or skipped the welcome flow: never show it again for this shop."""
    from .db import db
    db.set_setting("welcomed", True)
    return {"ok": True}


@app.post("/api/auth/setup")
async def auth_setup(body: NewUser, request: Request, response: Response):
    """First start only: make the owner account and log in."""
    user = accounts.create_first_owner(body.username, body.password)
    return _start_session(request, response, user)


@app.post("/api/auth/login")
async def auth_login(body: Credentials, request: Request, response: Response):
    user = await asyncio.to_thread(accounts.authenticate, body.username, body.password)
    return _start_session(request, response, user)


@app.post("/api/auth/logout")
async def auth_logout(request: Request, response: Response):
    token = token_from(request)
    if token:
        accounts.end_session(token)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


class PasswordChange(BaseModel):
    current_password: str
    new_password: str


@app.put("/api/auth/password")
async def change_password(body: PasswordChange, request: Request, response: Response,
                          user: User = Depends(current_user)):
    """Change your own password. Every other device is logged out; this one stays in."""
    if not await asyncio.to_thread(accounts.password_matches, user.id, body.current_password):
        raise HTTPException(403, "Current password is wrong")  # not 401: that would log this device out
    try:
        accounts.set_password(user.id, body.new_password)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return _start_session(request, response, user)


@app.get("/api/users", dependencies=[Depends(require_owner)])
async def list_users() -> list[User]:
    return accounts.list()


@app.post("/api/users")
async def create_user(body: NewUser, _: User = Depends(require_owner)) -> User:
    return accounts.create(body.username, body.password, body.role)


@app.delete("/api/users/{user_id}")
async def delete_user(user_id: int, owner: User = Depends(require_owner)):
    accounts.delete(user_id, owner)
    return {"ok": True}


class PasswordReset(BaseModel):
    password: str


@app.put("/api/users/{user_id}/password", dependencies=[Depends(require_owner)])
async def reset_password(user_id: int, body: PasswordReset):
    """The owner sets a new password for someone who forgot theirs."""
    if not accounts.get(user_id):
        raise HTTPException(404, "No such account")
    try:
        accounts.set_password(user_id, body.password)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"ok": True}


# ---------------------------------------------------------------- status and mode


@app.get("/api/health")
async def health():
    if settings.cloud_only:
        return {"ok": True, "cloud_only": True, "whisper_ready": False, "whisper_error": None,
                "counters": visitors.count(), **models.status()}
    return {"ok": True, "whisper_ready": whisper.ready, "whisper_error": whisper.error, **models.status()}


def _settings_body() -> dict:
    missing = missing_keys()
    return {
        "missing_keys": missing,
        # One line the UI can show as is, e.g. "GEMINI_API_KEY not set".
        "message": f"{', '.join(missing)} not set" if missing else None,
        "components": component_status(),
        # What reads orders right now: {"backend": "local" | "gemini" | "rules", "label": "Gemma (local)"}.
        "reducer": reducer_label(),
        "whisper_ready": whisper.ready,
        "shop": setup_store.shop.model_dump(),
    }


@app.get("/api/settings")
async def get_settings():
    return _settings_body()


# ---------------------------------------------------------------- menu


@app.get("/api/menu")
async def get_menu() -> Menu:
    return menu_store.menu


@app.get("/api/menu/presets")
async def menu_presets():
    """Ready-made menus to start from: [{id, count, sample: [dish names]}]."""
    return preset_list()


@app.post("/api/menu/presets/{preset_id}", dependencies=[Depends(require_owner)])
async def use_menu_preset(preset_id: str) -> Menu:
    """Replace the menu with a ready-made one (the owner edits prices afterwards)."""
    menu = preset_menu(preset_id)
    if menu is None:
        raise HTTPException(404, f"No preset {preset_id}")
    return menu_store.replace(menu)


@app.put("/api/menu", dependencies=[Depends(require_owner)])
async def put_menu(menu: Menu) -> Menu:
    try:
        return menu_store.replace(menu)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


# ---------------------------------------------------------------- operator voice


@app.post("/api/operator/enroll", dependencies=[Depends(require_owner)])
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


@app.delete("/api/operator/enroll", dependencies=[Depends(require_owner)])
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


@app.put("/api/shop", dependencies=[Depends(require_owner)])
async def put_shop(shop: Shop) -> Shop:
    """The UPI ID the bill's QR pays and the name shown in the customer's UPI app."""
    return setup_store.save_shop(shop)


# ---------------------------------------------------------------- orders


@app.get("/api/orders")
async def list_orders():
    return list(counter.orders.values())


@app.get("/api/orders/history")
async def order_history(date: str | None = Query(None, description="YYYY-MM-DD, default today"),
                        status: str | None = Query(None, pattern="^(live|confirmed|paid|discarded)$"),
                        limit: int = Query(200, ge=1, le=1000)):
    """The saved record of a day's orders, newest first, each with who confirmed, billed or discarded it."""
    return orders_db.history(date, status, limit)


@app.post("/api/orders/{order_id}/confirm")
async def confirm(order_id: str, user: User = Depends(current_user)):
    order, text = await counter.confirm(order_id, by=user.username)
    return {"order": order, "read_back": {"text": text, "language": order.language}}


@app.post("/api/orders/{order_id}/paid")
async def paid(order_id: str, user: User = Depends(current_user)):
    return {"order": await counter.paid(order_id, by=user.username)}


@app.post("/api/orders/{order_id}/discard")
async def discard(order_id: str, user: User = Depends(current_user)):
    return {"order": await counter.discard(order_id, by=user.username)}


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


@app.post("/api/reset", dependencies=[Depends(require_owner)])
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


@app.get("/api/hisaab/days")
async def hisaab_days(limit: int = Query(90, ge=1, le=1000)):
    """Every day with orders, newest first: sales, paid, discarded and still-open counts."""
    return orders_db.days(limit)


class TtsBody(BaseModel):
    text: str
    language: str = "hindi"


@app.post("/api/tts")
async def tts(body: TtsBody):
    """Read-back audio (MP3) from Sarvam Bulbul. Without a Sarvam key: 503 and the
    browser speaks the text itself with speechSynthesis."""
    if not use_smart_tts():
        return JSONResponse(status_code=503, content={"detail": "SARVAM_API_KEY not set", "fallback": "browser"})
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
                                     "language": detect_language(body.text)})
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
    if settings.multi_counter:
        # The online preview: this socket belongs to the browser's own counter,
        # and every task it starts inherits that.
        with visitors.use(visitors.get(ws.query_params.get("counter"))):
            await _counter_socket(ws)
    else:
        await _counter_socket(ws)


async def _counter_socket(ws: WebSocket):
    await ws.accept()
    if accounts.user_for_token(token_from(ws)) is None:
        # 4401: the browser shows the login screen instead of retrying.
        await ws.close(code=4401, reason="Log in first")
        return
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



# ---------------------------------------------------------------- the app itself
# The server also hands out the built frontend, so the whole app is one process
# on one port. Registered last, so /api and /ws always win.

if (settings.static_dir / "index.html").is_file():
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles

    _static = settings.static_dir.resolve()
    if (_static / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=_static / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    async def frontend(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "No such API endpoint")
        file = (_static / path).resolve()
        if path and file.is_file() and file.is_relative_to(_static):
            return FileResponse(file)  # fonts, icons, manifest
        return FileResponse(_static / "index.html")  # the app has one page


__all__ = ["app", "config"]
