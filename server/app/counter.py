"""The counter: every customer, slip and operator line, and the event stream.

One Counter per server. All browser sockets see the same slips; every change
goes out as a contract event through `hub.broadcast`. Operator actions from
REST (confirm, paid, edit...) come back as order.updated like everything else.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections import defaultdict
from contextvars import ContextVar
from datetime import datetime

from fastapi import WebSocket

from .asr.base import Transcript
from .asr.sarvam import sarvam
from .asr.whisper_local import whisper
from .config import reducer_timeout_s, settings, use_local_reducer, use_smart_asr, use_smart_reducer
from .db import new_order_uid, orders_db
from .menu import menu_store
from .models import CLIP_COLORS, OperatorLine, Order, OrderLine, now_iso
from .pipeline.speakers import SpeakerRouter
from .pipeline.vad import NoiseMeter
from .reducer.ids import first_free_line_id, highest_line_number
from .reducer.llm import reduce_llm
from .reducer.pricing import price_order, read_back_text
from .reducer.rules import detect_language, reduce_rules
from .scoped import Scoped

log = logging.getLogger(__name__)


class Hub:
    """Fan-out to every connected socket, and a recording for replay mode."""

    def __init__(self) -> None:
        self.clients: set[WebSocket] = set()
        self.recording: list[dict] = []
        self._t0 = time.monotonic()

    def restart_recording(self) -> None:
        self.recording = []
        self._t0 = time.monotonic()

    async def broadcast(self, event: dict) -> None:
        self.recording.append({"at": int((time.monotonic() - self._t0) * 1000), "event": event})
        dead = []
        for ws in list(self.clients):
            try:
                await ws.send_json(event)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    async def error(self, message: str) -> None:
        log.warning(message)
        await self.broadcast({"type": "error", "message": message})


class OrderError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


class Counter:
    def __init__(self) -> None:
        self.hub = Hub()
        self.router = SpeakerRouter()
        self.noise = NoiseMeter()
        self._reset_state()

    def _reset_state(self) -> None:
        self.orders: dict[str, Order] = {}
        self.customers: dict[str, str] = {}  # customer id → clip colour
        self.operator_lines: list[OperatorLine] = []
        self.edited: set[str] = set()
        self.touched: dict[str, float] = {}  # order id → last change (monotonic)
        self.stale_sent: set[str] = set()
        self.line_seq: dict[str, int] = {}  # order id → next line number; ids are never reused
        # order id → its row in the database. Ids like "o1" restart with the
        # counter; the uid keeps every run's orders apart in the records.
        self.uids: dict[str, str] = {}
        self._order_seq = 0
        self._turn_seq = 0
        self._llm_paused_until = 0.0  # monotonic; the rules read every turn until then
        self._locks: dict[str, asyncio.Lock] = defaultdict(asyncio.Lock)

    async def reset(self) -> None:
        self._reset_state()
        self.router.reset(keep_operator=True)
        self.hub.restart_recording()

    # ------------------------------------------------------------ snapshot

    def snapshot(self) -> list[dict]:
        """Events that rebuild the screen for a socket that just connected."""
        events: list[dict] = [{"type": "speaker.new", "customer_id": cid, "color": color}
                              for cid, color in self.customers.items()]
        events += [{"type": "order.updated", "order": o.model_dump()}
                   for o in self.orders.values() if o.status != "discarded"]
        if self.operator_lines:
            events.append({"type": "operator.line", "text": self.operator_lines[-1].text})
        if self.noise.high:
            events.append({"type": "noise.high"})
        events += [{"type": "order.stale", "order_id": oid} for oid in self.stale_sent]
        return events

    # ------------------------------------------------------------ customers

    def lock_for(self, key: str) -> asyncio.Lock:
        return self._locks[key]

    def next_turn_id(self) -> str:
        self._turn_seq += 1
        return f"t{self._turn_seq}"

    async def new_customer(self) -> str:
        n = len(self.customers) + 1
        customer_id = f"C{n}"
        color = CLIP_COLORS[(n - 1) % len(CLIP_COLORS)]
        self.customers[customer_id] = color
        await self.hub.broadcast({"type": "speaker.new", "customer_id": customer_id, "color": color})
        return customer_id

    def live_order(self, customer_id: str) -> Order | None:
        return next((o for o in self.orders.values() if o.customer_id == customer_id and o.status == "live"), None)

    def _new_order(self, customer_id: str) -> Order:
        self._order_seq += 1
        order = Order(id=f"o{self._order_seq}", customer_id=customer_id, color=self.customers[customer_id])
        self.orders[order.id] = order
        return order

    def next_line_number(self, order: Order) -> int:
        """Where new lines on this order start: past every id it has ever issued."""
        return first_free_line_id(order.lines, self.line_seq.get(order.id))

    def take_line_id(self, order: Order) -> str:
        n = self.next_line_number(order)
        self.line_seq[order.id] = n + 1
        return f"l{n}"

    def _issued(self, order: Order, lines: list[OrderLine]) -> None:
        """Record the ids a reducer handed out, so a later turn starts past them."""
        self.line_seq[order.id] = max(self.line_seq.get(order.id, 1), highest_line_number(lines) + 1)

    def operator_asked_recently(self, within_s: float = 20) -> bool:
        return bool(self.operator_lines) and time.monotonic() - self.operator_lines[-1].at < within_s

    # ------------------------------------------------------------ speech

    async def transcribe(self, samples) -> Transcript:
        keyterms = menu_store.menu.keyterms()
        if settings.cloud_only:
            # The online preview has no local speech model to fall back on.
            if not use_smart_asr():
                await self.hub.error("SARVAM_API_KEY not set: this online preview can't hear speech.")
                return Transcript(text="", failed=True)
            try:
                return await asyncio.wait_for(sarvam.transcribe(samples, keyterms), timeout=settings.asr_timeout_s)
            except Exception as exc:
                await self.hub.error(f"Speech recognition failed: {_short(exc)}")
                return Transcript(text="", failed=True)
        if use_smart_asr():
            try:
                return await asyncio.wait_for(sarvam.transcribe(samples, keyterms), timeout=settings.asr_timeout_s)
            except Exception as exc:
                await self.hub.error(f"Sarvam transcription failed, used local Whisper: {_short(exc)}")
        try:
            return await whisper.transcribe(samples, keyterms)
        except Exception as exc:
            await self.hub.error(f"Transcription failed: {_short(exc)}")
            return Transcript(text="", failed=True)

    async def operator_said(self, text: str) -> None:
        self.operator_lines = (self.operator_lines + [OperatorLine(text=text, at=time.monotonic())])[-10:]
        await self.hub.broadcast({"type": "operator.line", "text": text})

    async def apply_utterance(self, customer_id: str, text: str) -> tuple[Order, int, str]:
        """Run the reducer for one customer turn. Returns (order, reducer ms, reducer name)."""
        menu = menu_store.menu
        order = self.live_order(customer_id) or self._new_order(customer_id)
        now = time.monotonic()
        next_line = self.next_line_number(order)
        started = time.perf_counter()
        language = detect_language(text)
        used = "rules"
        if use_smart_reducer() and now >= self._llm_paused_until:
            try:
                lines, language = await asyncio.wait_for(
                    reduce_llm(order.lines, text, self.operator_lines, menu, now, next_line), timeout=reducer_timeout_s())
                used = "local" if use_local_reducer() else "gemini"
            except Exception as exc:
                lines = reduce_rules(order.lines, text, self.operator_lines, menu, now, next_line)
                await self._llm_failed(exc)
        else:
            # No model set up, or resting after a timeout / rate limit: the rules read it.
            lines = reduce_rules(order.lines, text, self.operator_lines, menu, now, next_line)
        llm_ms = int((time.perf_counter() - started) * 1000)

        self._issued(order, lines)
        order.lines = lines
        order.heard = order.heard + [text]
        order.language = language
        await self._publish(order)
        return order, llm_ms, used

    async def _llm_failed(self, exc: Exception) -> None:
        """The model didn't answer in time, hit its limit, or broke: the rules read
        this turn. After a timeout or a rate limit, the rules keep reading for
        LLM_COOLDOWN_S, so every turn doesn't wait the full timeout for a model
        that is struggling. Any other error only costs this one turn."""
        if _is_slow_or_limited(exc):
            self._llm_paused_until = time.monotonic() + LLM_COOLDOWN_S
            why = "is too slow" if isinstance(exc, (asyncio.TimeoutError, TimeoutError)) else "hit its usage limit"
            await self.hub.error(f"Order reader {why}; using the basic reader for {LLM_COOLDOWN_S} seconds.")
        else:
            await self.hub.error(f"Order reader failed, used the basic one: {_short(exc)}")

    # ------------------------------------------------------------ operator actions

    def get(self, order_id: str) -> Order:
        order = self.orders.get(order_id)
        if not order:
            raise OrderError(404, f"No order {order_id}")
        return order

    def _forget_voice(self, customer_id: str) -> None:
        """The customer is done: if they speak again, they are a new customer
        (see SpeakerRouter.retire_customer)."""
        if self.router.retire_customer(customer_id):
            log.info("Settled %s; their next words start a new customer", customer_id)

    async def confirm(self, order_id: str, by: str | None = None) -> tuple[Order, str]:
        order = self.get(order_id)
        if order.status not in ("live", "confirmed"):
            raise OrderError(409, f"Order {order_id} is {order.status}")
        if not order.lines:
            raise OrderError(409, "Slip is empty; nothing to confirm")
        _check_nothing_doubtful(order)
        order.status = "confirmed"
        self._forget_voice(order.customer_id)
        await self._publish(order, by=by)
        return order, read_back_text(order)

    async def paid(self, order_id: str, by: str | None = None) -> Order:
        order = self.get(order_id)
        if order.status == "discarded":
            raise OrderError(409, f"Order {order_id} was discarded")
        if order.status != "paid":
            _check_nothing_doubtful(order)
            order.status = "paid"
            self._forget_voice(order.customer_id)  # paid without a confirm first
            await self._publish(order, by=by)
        return order

    async def discard(self, order_id: str, by: str | None = None) -> Order:
        order = self.get(order_id)
        order.status = "discarded"
        self._forget_voice(order.customer_id)
        await self._publish(order, by=by)
        return order

    async def keep(self, order_id: str) -> Order:
        """The operator answered "Customer chala gaya?" with Keep."""
        order = self.get(order_id)
        await self._publish(order)
        return order

    async def patch_line(self, order_id: str, line_id: str, patch: dict) -> list[Order]:
        order = self.get(order_id)
        line = next((l for l in order.lines if l.id == line_id), None)
        if not line:
            raise OrderError(404, f"No line {line_id} on order {order_id}")
        menu = menu_store.menu
        self.edited.add(order.id)

        if patch.get("remove"):
            order.lines = [l for l in order.lines if l.id != line_id]
            await self._publish(order)
            return [order]

        if patch.get("accept_suggestion"):
            item = menu.by_name(line.suggestion) or menu.get(line.menu_item_id)
            if not item:
                raise OrderError(409, "This line has no suggestion to accept")
            line.menu_item_id, line.name, line.unit = item.id, item.name, item.unit
            line.confidence, line.suggestion = 1.0, None
        if "menu_item_id" in patch and patch["menu_item_id"] is not None:
            item = menu.get(patch["menu_item_id"])
            if not item:
                raise OrderError(422, f"{patch['menu_item_id']} is not on the menu")
            line.menu_item_id, line.name, line.unit = item.id, item.name, item.unit
            line.confidence, line.suggestion = 1.0, None
        if patch.get("quantity") is not None:
            if patch["quantity"] <= 0:
                order.lines = [l for l in order.lines if l.id != line_id]
                await self._publish(order)
                return [order]
            line.quantity = float(patch["quantity"])
            line.confidence = max(line.confidence, 1.0 if line.menu_item_id else line.confidence)
        if patch.get("modifiers") is not None:
            line.modifiers = list(patch["modifiers"])
        if patch.get("per_unit_modifiers") is not None:
            line.per_unit_modifiers = patch["per_unit_modifiers"]

        target_customer = patch.get("move_to_customer")
        if target_customer and target_customer != order.customer_id:
            if target_customer not in self.customers:
                raise OrderError(404, f"No customer {target_customer}")
            order.lines = [l for l in order.lines if l.id != line_id]
            target = self.live_order(target_customer) or self._new_order(target_customer)
            line.id = self.take_line_id(target)
            target.lines = _merge_lines(target.lines, [line])
            self.edited.add(target.id)
            await self._publish(order)
            await self._publish(target)
            return [order, target]

        await self._publish(order)
        return [order]

    async def merge(self, from_id: str, into_id: str) -> list[Order]:
        source, target = self.get(from_id), self.get(into_id)
        if source.id == target.id:
            raise OrderError(422, "Pick two different slips")
        if source.status != "live" or target.status != "live":
            raise OrderError(409, "Only live slips can be merged")
        moved = []
        for line in source.lines:
            line = line.model_copy(deep=True)
            line.id = self.take_line_id(target)
            moved.append(line)
        target.lines = _merge_lines(target.lines, moved)
        target.heard = target.heard + source.heard
        source.lines, source.status = [], "discarded"
        self._forget_voice(source.customer_id)
        self.edited.add(target.id)
        await self._publish(source)
        await self._publish(target)
        return [source, target]

    # ------------------------------------------------------------ plumbing

    async def _publish(self, order: Order, by: str | None = None) -> None:
        price_order(order, menu_store.menu)
        order.updated_at = now_iso()
        uid = self.uids.setdefault(order.id, new_order_uid())
        try:
            orders_db.save(uid, order, edited=order.id in self.edited, by=by)
        except Exception:  # the record is best effort; the counter must keep serving
            log.exception("Could not save order %s", order.id)
        self.touched[order.id] = time.monotonic()
        self.stale_sent.discard(order.id)
        await self.hub.broadcast({"type": "order.updated", "order": order.model_dump()})

    async def watch_stale(self) -> None:
        """The shop's own counter: check for stale slips every 5 s, forever."""
        while True:
            await asyncio.sleep(5)
            await self.check_stale()

    async def check_stale(self) -> None:
        """order.stale for a live slip nobody has touched for STALE_AFTER_S."""
        now = time.monotonic()
        for order in list(self.orders.values()):
            if order.status != "live" or order.id in self.stale_sent:
                continue
            if now - self.touched.get(order.id, now) >= settings.stale_after_s:
                self.stale_sent.add(order.id)
                await self.hub.broadcast({"type": "order.stale", "order_id": order.id})

    def save_replay(self, name: str | None) -> str:
        safe = re.sub(r"[^A-Za-z0-9_-]+", "-", name or "").strip("-") or datetime.now().strftime("run-%Y%m%d-%H%M%S")
        settings.replay_dir.mkdir(parents=True, exist_ok=True)
        path = settings.replay_dir / f"{safe}.json"
        path.write_text(json.dumps(self.hub.recording, ensure_ascii=False, indent=1), encoding="utf-8")
        return path.stem


def _check_nothing_doubtful(order: Order) -> None:
    """No bill while a line is still a "?": an item not on the menu, or a guess.

    The operator settles each one on the slip first: accept the suggestion,
    pick the menu item, or remove the line. Otherwise "pasta" or "diet ₹0"
    would go onto the bill and the QR amount.
    """
    doubtful = [line.name for line in order.lines if line.needs_review]
    if doubtful:
        raise OrderError(409, f"Check these first: {', '.join(doubtful)}")


def _merge_lines(base: list[OrderLine], extra: list[OrderLine]) -> list[OrderLine]:
    """Add lines; the same menu item with the same modifiers sums its quantity."""
    out = [l.model_copy(deep=True) for l in base]
    for line in extra:
        same = next((l for l in out if l.menu_item_id and l.menu_item_id == line.menu_item_id
                     and sorted(l.modifiers) == sorted(line.modifiers)), None)
        if same:
            same.quantity = round(same.quantity + line.quantity, 3)
            same.per_unit_modifiers += line.per_unit_modifiers
        else:
            out.append(line)
    return out


LLM_COOLDOWN_S = 60


def _is_slow_or_limited(exc: Exception) -> bool:
    """A timeout, or the provider saying "too many requests" / quota used up."""
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError)):
        return True
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    text = str(exc).upper()
    return code == 429 or "RESOURCE_EXHAUSTED" in text or "429" in text or "RATE LIMIT" in text or "QUOTA" in text


def _short(exc: Exception) -> str:
    text = str(exc) or exc.__class__.__name__
    return text if len(text) < 160 else text[:157] + "..."


# The shop's counter, or the visitor's own on the online preview (see scoped.py).
active_counter: ContextVar[Counter | None] = ContextVar("active_counter", default=None)
counter: Counter = Scoped(active_counter, Counter())  # type: ignore[assignment]
