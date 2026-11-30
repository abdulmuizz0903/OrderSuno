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
from datetime import datetime

from fastapi import WebSocket

from .asr.base import Transcript
from .asr.sarvam import sarvam
from .asr.whisper_local import whisper
from .config import settings, use_smart_asr, use_smart_reducer
from .hisaab import Hisaab, hisaab
from .menu import MenuStore, menu_store
from .models import CLIP_COLORS, OperatorLine, Order, OrderLine, now_iso
from .pipeline.speakers import SpeakerRouter
from .pipeline.vad import NoiseMeter
from .shop import SetupStore, setup_store
from .reducer.llm import reduce_llm
from .reducer.pricing import price_order, read_back_text
from .reducer.rules import detect_language, reduce_rules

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
    """One counter's slips, customers and voices, with its own menu, shop
    details and day book. The shop's own install has exactly one, saved to
    disk; the public demo gives every browser its own, kept in memory."""

    def __init__(self, menu: MenuStore = menu_store, setup: SetupStore = setup_store, book: Hisaab = hisaab) -> None:
        self.menu_store = menu
        self.setup = setup
        self.book = book
        self.last_used = time.monotonic()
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
        self._order_seq = 0
        self._turn_seq = 0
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

    def operator_asked_recently(self, within_s: float = 20) -> bool:
        return bool(self.operator_lines) and time.monotonic() - self.operator_lines[-1].at < within_s

    # ------------------------------------------------------------ speech

    async def transcribe(self, samples) -> Transcript:
        keyterms = self.menu_store.menu.keyterms()
        if settings.cloud_only:
            # The online demo has no local speech model to fall back on.
            if not use_smart_asr():
                await self.hub.error("SARVAM_API_KEY not set: this online demo can't hear speech.")
                return Transcript(text="", failed=True)
            try:
                return await asyncio.wait_for(sarvam.transcribe(samples, keyterms), timeout=settings.asr_timeout_s)
            except Exception as exc:
                await self.hub.error(f"Sarvam transcription failed: {_short(exc)}")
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
        menu = self.menu_store.menu
        order = self.live_order(customer_id) or self._new_order(customer_id)
        now = time.monotonic()
        started = time.perf_counter()
        language = detect_language(text)
        used = "rules"
        if use_smart_reducer():
            try:
                lines, language = await asyncio.wait_for(
                    reduce_llm(order.lines, text, self.operator_lines, menu, now), timeout=settings.llm_timeout_s)
                used = "gemini"
            except Exception as exc:
                await self.hub.error(f"Smart reducer failed, used the basic one: {_short(exc)}")
                lines = reduce_rules(order.lines, text, self.operator_lines, menu, now)
        else:
            lines = reduce_rules(order.lines, text, self.operator_lines, menu, now)
        llm_ms = int((time.perf_counter() - started) * 1000)

        order.lines = lines
        order.heard = order.heard + [text]
        order.language = language
        await self._publish(order)
        return order, llm_ms, used

    # ------------------------------------------------------------ operator actions

    def get(self, order_id: str) -> Order:
        order = self.orders.get(order_id)
        if not order:
            raise OrderError(404, f"No order {order_id}")
        return order

    async def confirm(self, order_id: str) -> tuple[Order, str]:
        order = self.get(order_id)
        if order.status not in ("live", "confirmed"):
            raise OrderError(409, f"Order {order_id} is {order.status}")
        if not order.lines:
            raise OrderError(409, "Slip is empty; nothing to confirm")
        order.status = "confirmed"
        await self._publish(order)
        return order, read_back_text(order)

    async def paid(self, order_id: str) -> Order:
        order = self.get(order_id)
        if order.status == "discarded":
            raise OrderError(409, f"Order {order_id} was discarded")
        if order.status != "paid":
            order.status = "paid"
            self.book.record(order, order.id in self.edited)
            await self._publish(order)
        return order

    async def discard(self, order_id: str) -> Order:
        order = self.get(order_id)
        order.status = "discarded"
        await self._publish(order)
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
        menu = self.menu_store.menu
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
            line.id = _next_line_id(target.lines)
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
            line.id = _next_line_id(target.lines + moved)
            moved.append(line)
        target.lines = _merge_lines(target.lines, moved)
        target.heard = target.heard + source.heard
        source.lines, source.status = [], "discarded"
        self.edited.add(target.id)
        await self._publish(source)
        await self._publish(target)
        return [source, target]

    # ------------------------------------------------------------ plumbing

    async def _publish(self, order: Order) -> None:
        price_order(order, self.menu_store.menu)
        order.updated_at = now_iso()
        self.touched[order.id] = time.monotonic()
        self.stale_sent.discard(order.id)
        await self.hub.broadcast({"type": "order.updated", "order": order.model_dump()})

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


def _next_line_id(lines: list[OrderLine]) -> str:
    nums = [int(l.id[1:]) for l in lines if l.id[1:].isdigit()]
    return f"l{max(nums, default=0) + 1}"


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


def _short(exc: Exception) -> str:
    text = str(exc) or exc.__class__.__name__
    return text if len(text) < 160 else text[:157] + "..."


_COUNTER_ID = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


class Counters:
    """Which counter a request belongs to.

    Normally there is one: the shop's own, saved to disk. With MULTI_COUNTER
    (the public demo) every browser sends its own id and gets a private
    counter in memory, so visitors never see each other's slips or change each
    other's menu, operator voice or UPI ID. Idle counters are dropped once
    there are more than MAX_COUNTERS.
    """

    def __init__(self) -> None:
        self.default = Counter()
        self._by_id: dict[str, Counter] = {}

    def get(self, counter_id: str | None) -> Counter:
        if not settings.multi_counter or not counter_id or not _COUNTER_ID.match(counter_id):
            self.default.last_used = time.monotonic()
            return self.default
        found = self._by_id.get(counter_id)
        if found is None:
            self._evict_idle()
            found = Counter(menu=MenuStore(in_memory=True), setup=SetupStore(in_memory=True),
                            book=Hisaab(in_memory=True))
            self._by_id[counter_id] = found
        found.last_used = time.monotonic()
        return found

    def all(self) -> list[Counter]:
        return [self.default, *self._by_id.values()]

    def _evict_idle(self) -> None:
        while len(self._by_id) >= settings.max_counters:
            idle = [(c.last_used, cid) for cid, c in self._by_id.items() if not c.hub.clients]
            if not idle:
                return
            self._by_id.pop(min(idle)[1])

    async def watch_stale(self) -> None:
        while True:
            await asyncio.sleep(5)
            for c in self.all():
                await c.check_stale()


counters = Counters()
counter = counters.default  # the shop's own counter (and the one tests use)
