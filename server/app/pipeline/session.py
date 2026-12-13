"""One audio stream (a mic socket or an uploaded clip) through the pipeline.

frames → VAD turns → voice embedding → operator / customer
       → transcription → reducer → order.updated + latency

Turns go through one queue in arrival order, so speaker assignment is
deterministic. Transcription and reducing then run per voice: two customers
are transcribed in parallel, but one customer's turns stay in order.
"""

from __future__ import annotations

import asyncio
import logging
import time

import numpy as np

from ..asr.base import is_filler
from ..reducer.rules import detect_language
from .audio import SAMPLE_RATE, pcm16_to_float
from .models import ensure_files, models
from .speakers import OPERATOR, Match, split_by_speaker
from .vad import Segment, StreamingVad

log = logging.getLogger(__name__)
speaker_log = logging.getLogger("ordersuno.speakers")  # DATA_DIR/speakers.log, next to each match


class AudioSession:
    def __init__(self, counter) -> None:
        self.counter = counter
        self.paused = False
        self._vad: StreamingVad | None = None
        self._queue: asyncio.Queue[Segment | None] = asyncio.Queue()
        self._worker = asyncio.create_task(self._run())
        self._jobs: set[asyncio.Task] = set()
        self._warned = False

    # ------------------------------------------------------------ input

    def feed_pcm16(self, data: bytes) -> None:
        if self.paused:
            return
        self.feed(pcm16_to_float(data))

    def feed(self, samples: np.ndarray) -> None:
        vad = self._get_vad()
        if vad is None:
            return
        segments, speech, level = vad.accept(samples)
        event = self.counter.noise.update(level, speech, time.monotonic())
        if event:
            self._spawn(self.counter.hub.broadcast({"type": event}))
        for seg in segments:
            self._queue.put_nowait(seg)

    def pause(self) -> None:
        self.paused = True
        if self._vad:
            self._vad.reset()  # a half-heard turn is dropped, not glued to the next one

    def resume(self) -> None:
        self.paused = False

    async def finish(self) -> None:
        """End of a clip: flush the last turn and wait for every result."""
        if self._vad:
            for seg in self._vad.flush():
                self._queue.put_nowait(seg)
        self._queue.put_nowait(None)
        await self._worker
        if self._jobs:
            await asyncio.gather(*self._jobs, return_exceptions=True)

    def close(self) -> None:
        self._worker.cancel()
        for job in self._jobs:
            job.cancel()

    # ------------------------------------------------------------ pipeline

    def _get_vad(self) -> StreamingVad | None:
        if self._vad is None:
            try:
                ensure_files()
                self._vad = StreamingVad()
            except Exception as exc:
                if not self._warned:
                    self._warned = True
                    self._spawn(self.counter.hub.error(f"Speech detection is not ready: {exc}"))
                return None
        return self._vad

    def _spawn(self, coro) -> None:
        task = asyncio.create_task(coro)
        self._jobs.add(task)
        task.add_done_callback(self._jobs.discard)

    async def _run(self) -> None:
        while True:
            seg = await self._queue.get()
            if seg is None:
                return
            try:
                started = time.perf_counter()
                embedder = models.embedder()
                parts = await asyncio.to_thread(split_by_speaker, seg.samples, embedder)
                for a, b in parts:
                    part = Segment(seg.samples[a:b], seg.start_s + a / SAMPLE_RATE, seg.vad_ms)
                    embedding = await asyncio.to_thread(embedder.embed, part.samples)
                    match = self.counter.router.assign(embedding, part.duration_s)
                    diar_ms = int((time.perf_counter() - started) * 1000)
                    key = OPERATOR if match.is_operator else match.voice.key
                    # Created in arrival order and locked first thing: FIFO per voice.
                    self._spawn(self._turn(part, match, key, diar_ms))
            except Exception as exc:
                log.exception("Turn failed in diarization")
                await self.counter.hub.error(f"Could not tell who spoke: {exc}")

    async def _turn(self, seg: Segment, match: Match, key: str, diar_ms: int) -> None:
        counter = self.counter
        async with counter.lock_for(key):
            transcript = await counter.transcribe(seg.samples)
            text = transcript.text.strip()

            if match.is_operator:
                if text and not is_filler(text):
                    await counter.operator_said(text)
                return

            voice = match.voice
            useless = not text or (is_filler(text) and not counter.operator_asked_recently())
            if useless:
                # No slip for a cough or a passer-by's "hmm". But if transcription
                # failed, they did speak: keep the voice for their next sentence.
                if not transcript.failed:
                    counter.router.forget(voice)
                return
            if voice.customer_id is None:  # someone new, or back after their order was settled
                voice.customer_id = await counter.new_customer()
                voice.retired = False
            speaker_log.info("  %s/%s said: %s", voice.key, voice.customer_id, text)

            await counter.hub.broadcast({
                "type": "transcript.partial", "customer_id": voice.customer_id,
                "turn_id": counter.next_turn_id(), "text": text, "language": detect_language(text),
            })
            _, llm_ms, _ = await counter.apply_utterance(voice.customer_id, text)
            await counter.hub.broadcast({"type": "latency", "stages": {
                "vad": seg.vad_ms, "diar": diar_ms, "asr": transcript.latency_ms, "llm": llm_ms}})


async def run_clip(counter, samples: np.ndarray, realtime: bool = False) -> None:
    """Play a whole recording through a fresh session (demo and tests)."""
    session = AudioSession(counter)
    frame = SAMPLE_RATE // 50  # 20 ms, like the browser
    try:
        for i in range(0, len(samples), frame):
            session.feed(samples[i:i + frame])
            if realtime:
                await asyncio.sleep(0.02)
            elif i % (frame * 50) == 0:
                await asyncio.sleep(0)  # let finished turns move on
        # A short tail of silence closes the last turn like a real pause would.
        session.feed(np.zeros(SAMPLE_RATE, dtype=np.float32))
        await session.finish()
    finally:
        session.close()
