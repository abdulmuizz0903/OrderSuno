# OrderSuno: Build Plan

Voice-first order taking for busy Indian counters. Customers speak, slips write themselves, the operator confirms and bills.

The demo goal fits in one sentence: **two people order over each other in Hinglish, one changes their mind, and within 3 seconds the screen shows two correct, priced orders that the operator bills with one tap.** Every decision below serves that moment.

---

## 0. Scope

**P0: must work live in the demo**
- Live mic produces one slip per customer with structured, priced line items
- A change of mind updates the existing slip, with no duplicates
- Operator voice is enrolled, and the operator's questions are used as context
- Unclear items are flagged with "?" and fixed in one tap
- Confirm triggers a spoken read-back, then a bill and UPI QR
- Demo mode plays recorded counter audio into the same pipeline, from the browser

**P1: build if P0 is solid**
- Noise slider in demo mode (mixes canteen noise into the clip live)
- Latency panel showing each pipeline stage in milliseconds
- Hisaab screen: the day's sales, generated from confirmed orders
- Move a line to another customer, merge two slips

**P2: cut unless there is spare time**
- Hindi and Bengali UI toggle (the UI stays English with Hinglish alerts)
- Real thermal printer, kitchen display, multi-device sync, login

---

## 1. Architecture

```
 BROWSER (React PWA)                         BACKEND (FastAPI, Python)
 ┌──────────────────────┐   binary PCM    ┌───────────────────────────────────────┐
 │ mic → AudioWorklet   │ ──────────────▶ │ VAD (silero)                          │
 │ 16 kHz mono, 20 ms   │    WebSocket    │   ↓                                   │
 │                      │                 │ streaming diarization (diart)         │
 │ Counter screen       │                 │   ↓                                   │
 │  rail + slips        │                 │ speaker router: operator or C1, C2... │
 │  bill sheet          │                 │   ↓                                   │
 │  demo panel          │                 │ turn segmenter (1.5 s pause / 8 s max)│
 │                      │                 │   ↓                                   │
 │                      │                 │ TranscriptionService                  │
 │                      │                 │   (Sarvam Saaras v4, codemix mode)    │
 │                      │                 │   ↓                                   │
 │                      │   JSON events   │ OrderReducer (LLM, JSON schema)       │
 │                      │ ◀────────────── │   ↓                                   │
 └──────────────────────┘                 │ pricing + validation → OrderStore     │
                                          └───────────────────────────────────────┘
```

**Golden rule: agree on the WebSocket event contract (section 3.6) in the first hour.** The frontend builds against a mock server that replays fake events, so nobody waits for anybody.

---

## 2. Team split

Two people, so the split follows one rule: **anything that runs on the server belongs to Abdul Muizz, and anything that runs in the browser or ends up on video belongs to Babar.** Each owns their side end to end and nobody waits on the other.

| Person | Owns | First deliverable |
|---|---|---|
| Abdul Muizz | Backend: audio pipeline (VAD, diarization, operator match), Sarvam transcription and TTS, order reducer, menu and pricing, counter audio clips and ground truth | Recorded clip in, priced orders out, reducer passing 20 fixture tests |
| Babar | Frontend: every screen, motion, mic capture, demo mode, replay mode; the demo video, backup video and build-by-voice recording | Counter screen running on mock events |

The backend is the heavier side, so demo-related work deliberately sits in the browser. Demo mode plays clip files through Web Audio into the same socket as the mic, and replay mode replays a saved event stream in the browser. Neither needs any extra backend code.

The hackathon theme is building by voice, so both of you write code and prompts by dictating with Wispr Flow. Babar screen-records 2 to 3 minutes of this for the submission.

For the live demo you need a third voice: Babar runs the device as the operator, while Abdul Muizz and one friend (or a willing judge) play customers.

---

## 3. Backend plan

### 3.1 Stack
- Python 3.11, FastAPI, uvicorn, native WebSockets
- `silero-vad` for speech detection and the noise metric
- `diart` for real-time diarization (built on pyannote; needs a Hugging Face token with the pyannote model terms accepted)
- pyannote embedding model for operator voice matching
- `pydantic` v2 for every model and for validating LLM output
- `sarvamai` Python SDK for Saaras v4 speech-to-text and Bulbul text-to-speech
- `httpx` for any other provider calls
- SQLite through `sqlmodel` for menu, orders and the Hisaab log (in-memory is fine for day one)
- LLM: a fast model with structured JSON output. Speed matters more than size here.

Use a GPU machine for diarization if you can. On CPU, raise the step size and cap at 3 simultaneous speakers.

### 3.2 Transcription: Sarvam Saaras v4
Wispr's API has limited access, so listening runs on Sarvam AI's Saaras v4 (`saaras:v4`), their latest speech-to-text model. It is built for Indian speech: 22 Indian languages plus English, code-mixing, dialects and noisy audio.

How we use it:
- **Endpoint:** REST `/speech-to-text`, one call per speaker turn. The REST endpoint accepts up to 30 s of audio and our turns are capped at 8 s, so every turn fits in one call.
- **Mode:** `codemix`. English words come back in English and Indic words in their native script, which matches how customers actually talk ("दो chai, एक bun maska"). If the reducer struggles with mixed scripts, switch to `translit` (everything in Roman script) and compare on the fixture clips.
- **Language:** auto-detect, so Hindi, Bengali and English speakers need no setting.
- **Keyterms:** pass the menu's item names and aliases as `keyterms` so local names like "bun maska" and "Parle-G" are recognised more reliably. Rebuild the list whenever the menu changes.
- **Streaming (P1):** Sarvam also offers WebSocket streaming. Add it later for live partial text, so handwriting appears on the slip while the customer is still talking. P0 uses REST per turn because it is simpler to debug.
- **Diarization:** Sarvam documents diarized output for its batch API, which is too slow for a live counter. Live speaker separation stays with diart (section 3.3). Use Sarvam's batch diarization offline to cross-check speaker labels on the demo clips.

Keep the key in `SARVAM_API_KEY` on the server only, never in the browser. Get the key and run `saaras:v4` on 3 test clips in hour 0, so surprises show up early.

Keep transcription behind one interface so the provider is a setting, not a rewrite:

```python
class TranscriptionService(Protocol):
    async def transcribe(self, pcm: bytes, keyterms: list[str]) -> Transcript: ...

class Transcript(BaseModel):
    text: str
    language: str | None       # as detected by the provider
    confidence: float | None   # only if the provider returns one
    latency_ms: int
```

Implement `SarvamProvider` first. A `FallbackProvider` is optional insurance against rate limits on demo day.

### 3.3 Pipeline, step by step
1. **Ingest.** `/ws/counter` receives 20 ms binary frames (PCM16, 16 kHz, mono) into a ring buffer.
2. **VAD.** silero drops non-speech frames. Emit a rolling noise level; if it stays high with no speech for 10 s, send `noise.high`.
3. **Diarization.** diart with a 5 s window and 500 ms step labels each speech region. Map diart's labels to stable customer IDs (`C1`, `C2`, ...). An unseen label creates a new customer and sends `speaker.new`.
4. **Operator match.** At setup, the operator speaks for 10 s and we store their embedding. Any turn whose embedding has cosine similarity above 0.70 (tune this on real audio) is labelled `OPERATOR` and never creates a slip.
5. **Turn segmenting.** Close a turn after a 1.5 s pause or 8 s of continuous speech, then send the turn audio for transcription.
6. **Transcription.** Send the turn to Saaras v4 with the menu keyterms. Discard empty text and filler-only turns ("hmm", "acha") unless they answer an operator question, because a "haan" after "spicy chalega?" matters. Send `transcript.partial` so the slip can show the handwriting immediately.
7. **Order reducer.** Call the LLM with the customer's current order JSON, their new utterance, the last 3 operator lines with timestamps, the menu with aliases, and the number-word table. It returns the **full updated order**, not a diff. Full state is idempotent and much easier to debug.
8. **Pricing and validation.** The server computes every price from the menu; the LLM never does arithmetic. Unknown items become `not_on_menu`, and items with confidence below 0.75 get `needs_review: true`.
9. **Broadcast** `order.updated`.

**Latency budget (speech ends to slip updates): under 2.5 s.** Targets: VAD 30 ms, diarization 500 ms, transcription 800 ms, LLM 900 ms, rest 200 ms. Log every stage; the demo panel displays them.

### 3.4 Data models

```python
class MenuItem(BaseModel):
    id: str
    name: str
    aliases: list[str]
    price: Decimal          # per unit
    unit: Literal["piece", "cup", "plate", "kg", "gram", "packet"]
    modifiers: list[str]

class OrderLine(BaseModel):
    id: str
    menu_item_id: str | None     # None when not on menu
    heard_as: str
    quantity: Decimal
    modifiers: list[str]
    per_unit_modifiers: list[dict] = []   # e.g. one chai of three with kam cheeni
    line_total: Decimal          # computed by server
    confidence: float
    needs_review: bool
    suggestion: str | None       # e.g. "Samosa"

class Order(BaseModel):
    id: str
    customer_id: str             # C1, C2...
    color: str
    lines: list[OrderLine]
    total: Decimal
    status: Literal["live", "confirmed", "paid", "discarded"]
    language: str
    heard: list[str]             # raw transcript lines
    updated_at: datetime
```

### 3.5 REST endpoints
| Method | Path | Purpose |
|---|---|---|
| GET / PUT | `/menu` | Read or replace the menu |
| POST | `/operator/enroll` | Upload 10 s of operator audio |
| POST | `/orders/{id}/confirm` | Lock the order, return read-back text |
| POST | `/orders/{id}/paid` | Mark paid, write to the Hisaab log |
| POST | `/orders/{id}/discard` | Drop the order |
| PATCH | `/orders/{id}/lines/{line_id}` | Manual edit, accept a suggestion, or move the line to another customer |
| POST | `/orders/merge` | Merge two slips |
| GET | `/hisaab?date=` | Day summary |
| POST | `/tts` | `{text, language}` returns read-back audio from Sarvam Bulbul |

### 3.6 WebSocket contract (freeze this first)
Client to server: binary audio frames, plus JSON `{ "type": "pause" }` or `{ "type": "resume" }`.

Server to client:
```json
{ "type": "speaker.new",        "customer_id": "C2", "color": "parrot" }
{ "type": "transcript.partial", "customer_id": "C2", "text": "ek maggi extra cheese", "language": "hinglish" }
{ "type": "order.updated",      "order": { ... } }
{ "type": "operator.line",      "text": "Maggi spicy chalega?" }
{ "type": "noise.high" }
{ "type": "order.stale",        "order_id": "..." }
{ "type": "latency",            "stages": { "vad": 28, "diar": 470, "asr": 760, "llm": 880 } }
```

### 3.7 Reducer prompt essentials
- Role: turn one customer's counter speech into an order using only this menu.
- Inputs: current order, new utterance, recent operator lines, menu with aliases, number words (ek/one, do/dui/two, teen/tin/three, char/four, paanch/five, aadha/half = 0.5, dedh = 1.5, dhai = 2.5, pav/quarter = 0.25).
- Rules: the latest quantity wins; "cancel", "rehne do", "nahi chahiye" and "hatao" remove the referenced item; an operator question followed by a customer yes or no edits the item the question was about; never invent items; return JSON only.
- Test with 20 fixtures before touching live audio: mind changes, cancellations, weights ("aadha kilo cheeni"), per-unit modifiers ("teen chai, ek mein cheeni kam"), Bengali numbers, and items not on the menu.

### 3.8 Demo assets
- One joint field visit early on (about 1 hour, around hour 8): Abdul Muizz records three 60 s audio clips at a real tea stall or canteen (ask the owner first) with 3 customers, overlapping speech, one change of mind and one unclear item. Babar films the counter at the same time for the demo video.
- Write down the true orders for each clip in `demo/ground_truth.json`. This gives you a real accuracy number to show judges, such as "84% of orders needed no edits".
- Keep a separate canteen-noise track so the noise slider can mix it in live.

### 3.9 Stage insurance
- **Replay mode:** the backend saves the event stream from a good run as JSON; the frontend replays it with the original timing. If the venue network or an API fails mid-demo, switch to it and tell the judges it is a recorded run.
- Phone hotspot as a backup network.
- A 90-second backup video of the full flow.

---

## 4. Frontend plan

### 4.1 Stack
- Vite, React, TypeScript
- Tailwind with the custom tokens below, defined as CSS variables
- Zustand for state
- Framer Motion, used for exactly two animations
- AudioWorklet for mic capture and downsampling to 16 kHz
- Demo mode: clip files play through Web Audio into the same AudioWorklet and socket as the mic, with the noise track mixed in through a gain node controlled by the noise slider
- `qrcode` for UPI QR: `upi://pay?pa=<vpa>&pn=<shop>&am=<total>&cu=INR`
- Read-backs play audio from Sarvam's Bulbul text-to-speech through the backend (`POST /tts`), so every phone gets the same natural Hindi or Bengali voice. Browser `speechSynthesis` is the offline fallback.
- Print stylesheet for a 58 mm receipt
- Installable as a PWA so it opens full screen on the counter phone

### 4.2 Design theme: steel counter, carbon slips

**The idea.** Every dhaba and kirana already has an order system made of objects: a carbon-copy order pad with yellow slips and blue carbon writing, a steel rail where kitchen tickets hang, and a spike where finished bills get stabbed. We build the interface out of those objects. An operator understands it instantly because it looks like their own counter, and judges remember it because no other team will look like this.

**Palette**

| Token | Hex | Use |
|---|---|---|
| `steel` | `#C7CED1` | App background, the brushed steel counter |
| `steel-deep` | `#8E989D` | The rail, dividers, inactive controls |
| `slip` | `#FFF2A8` | Order slips, carbon-copy yellow |
| `carbon` | `#24338F` | Handwritten "heard" text, carbon-paper blue |
| `ink` | `#1E222B` | Printed line items, totals, primary buttons |
| `chili` | `#C62D2D` | "?" flags, cancel, errors |

Customer clip colours, taken from truck art: `marigold #F0A30A`, `parrot #3E9B4F`, `rani #D1386C`, `peacock #12707A`. Each customer gets one colour on the clip at the top of their slip, and nowhere else.

Night counter (dark mode, for evening shifts): background `#2A3035`, rail `#4A545A`, slips dim to `#E8DB8F`, ink stays dark on the slips.

**Type**
- **Anek** (Latin, Devanagari and Bangla, by Ek Type, on Google Fonts) for all UI and printed line items. It covers every script we need in one family. Use the width axis with intent: condensed for totals so big numbers fit, normal for everything else. Always use tabular numerals for prices.
- **Kalam** only for the "heard" text on slips, so it reads like a waiter's pen.
- Scale: 14, 17, 22, 30, 44 px. Body text never goes below 17 px, because the operator reads it at arm's length in a 1-second glance.

**Layout: tablet landscape**
```
┌──────────────────────────────────────────────────────────────────┐
│ ● Listening  ▁▃▅▂            OrderSuno              Pause  Hisaab │
├══════════════════════════ steel rail ════════════════════════════┤
│   [C1]           [C2]            [C3]                     ║ spike │
│ ┌────────────┐ ┌────────────┐ ┌────────────┐              ║   │   │
│ │ do kadak   │ │ ek maggi   │ │ aadha kilo │              ║  ▓▓▓  │
│ │ chai aur...│ │ extra...   │ │ cheeni...  │              ║  ▓▓▓  │
│ │ 3  Chai    │ │ 1  Maggi   │ │ 0.5 kg Sugar│             ║  ▓▓▓  │
│ │   kadak    │ │   cheese   │ │ ? 2 Parle-G │             ║       │
│ │ 1  Bun     │ │   kam spicy│ │             │             ║  12   │
│ │ ₹75        │ │ ₹50        │ │ ₹42.50      │             ║ done  │
│ │ [Confirm]  │ │ [Confirm]  │ │ [Confirm]   │             ║       │
│ └────────────┘ └────────────┘ └────────────┘              ║       │
├──────────────────────────────────────────────────────────────────┤
│ You: "Maggi spicy chalega?"                                       │
└──────────────────────────────────────────────────────────────────┘
```

**Layout: phone portrait.** The rail runs across the top. Slips scroll sideways, showing one full slip and the edge of the next. The spike becomes a "12 done" badge in the top bar.

Slip text is left aligned. Totals and prices are right aligned with tabular numerals, so a column of prices lines up.

**Slip anatomy**
- Coloured clip at the top with the customer label (C1)
- Perforated top edge, made with a CSS radial-gradient mask
- "Heard" line in Kalam, carbon blue
- Printed line items in Anek, ink
- Flagged lines in chili with a suggestion chip ("Samosa?")
- Total in condensed Anek at 44 px
- Confirm button full width; Edit and Discard as smaller text buttons

Slips grow with their content, so heights differ. Each slip has a fixed tilt between -1° and 1°. Use one hard paper shadow (a short offset, no blur), not soft grey card shadows. No identical rounded cards anywhere.

**The signature moment: scribble to print.** Spend all the boldness here. While a customer speaks, their words write onto the slip in blue Kalam, slightly uneven, like a waiter's pen. When the reducer returns, the handwriting shrinks to one small "heard" line and the printed line items press in like a rubber stamp (scale 1.04 to 1 over 150 ms). This one motion shows the whole product: messy speech becomes a bill. Nothing else on screen moves on its own.

**Motion that answers an action**
- Changed line: a marker-swipe highlight that fades over 1 s
- Confirm: the slip tears at the perforation and drops onto the spike
- `prefers-reduced-motion`: all of the above become simple crossfades

### 4.3 Screens
1. **Counter** (main): rail, slips, spike, operator line, noise banner
2. **Bill sheet**: receipt preview, UPI QR, Print bill, Paid
3. **Menu**: editable item list styled like a painted dhaba menu board header, with a plain table underneath
4. **Operator voice**: one large mic button, the sentence to read aloud, and a live waveform
5. **Hisaab**: the day on a ruled khata page: total sales, order count, top items, and edit rate
6. **Demo panel** (opens with `?demo=1` or a long-press on the logo): clip picker, noise slider, per-stage latency in ms

### 4.4 Copy
Sentence case everywhere, in plain words. The operator sees Hinglish alerts; the UI language toggles between English, Hindi and Bengali.

| Moment | Copy |
|---|---|
| Listening | Sun raha hai |
| Empty counter | Counter khaali hai. Jaise hi koi order bolega, slip yahan aayegi. |
| Too noisy | Bahut shor hai. Phone ko customer ke paas rakhein. |
| Unclear item | Samosa? (tap to accept) |
| Not on menu | Menu mein nahi: "pakoda", with an Add to menu button |
| Stale slip | Customer chala gaya? Keep or Discard |
| Confirm flow | Confirm, then the toast "Confirmed" |
| Bill | Print bill, Show UPI QR, Paid |

An action keeps the same name from button to toast. Errors say what happened and what to do, with no apologies.

### 4.5 Components and state
- `useCounterSocket()`: connects, streams audio, dispatches events
- Store: `orders`, `speakers`, `operatorLine`, `noiseHigh`, `latency`, `connection`
- Components: `TopBar`, `Rail`, `Slip`, `SlipLine`, `FlagChip`, `Spike`, `BillSheet`, `MenuPage`, `EnrollPage`, `HisaabPage`, `DemoPanel`
- `mockServer.ts`: replays a scripted event list so the UI can be built before the backend exists

### 4.6 Quality floor
- 48 px minimum touch targets, usable one-handed
- Visible keyboard focus, WCAG AA contrast on every surface
- Works on a cheap Android phone in Chrome; test on one early

---

## 5. Timeline

Sized for about 48 working hours. Compress the same order if the deadline is shorter.

| Hours | Abdul Muizz: backend | Babar: frontend and video |
|---|---|---|
| 0 to 3 | Freeze the event contract together. FastAPI skeleton, WebSocket echo, Sarvam key tested on 3 clips | Freeze the event contract together. Repo, Vite app, tokens, fonts, mock event script |
| 3 to 12 | Menu model, reducer with 20 fixture tests, VAD and diarization offline. Field visit for audio clips | Counter screen on mock events, slip anatomy, scribble-to-print. Field visit to film the counter |
| 12 to 20 | Live streaming, turn segmenting, Saaras transcription, reducer and pricing wired in | Mic capture, live socket, bill sheet, UPI QR |
| 20 to 28 | Operator enrollment and matching, flags, cancellations, Bulbul `/tts` endpoint | Read-back playback, demo mode with noise slider, latency panel, phone layout |
| 28 to 36 | Tune diarization and the reducer on the field clips, save replay streams | Hisaab, replay mode, move-line and merge, reduced motion |
| 36 to 44 | Fix the top 3 live failures, measure edit rate against ground truth | Polish, first cut of the demo video |
| 44 to 48 | Code freeze, rehearse the pitch together | Final demo video and backup video, rehearse the pitch together |

Sync for 10 minutes every 6 hours: what's done, what's blocked, and whether the contract needs to change. Change the contract only in a sync, never silently.

**Code freeze 4 hours before the deadline.** After that, only fix bugs that appear in the demo script.

---

## 6. Demo script (3 minutes)

| Time | Beat |
|---|---|
| 0:00 | Play 15 s of real chai-counter chaos with a black screen. Ask: "How many chai were in that order?" |
| 0:20 | The problem in one line: the counter person is the entire order system, and they run on memory. |
| 0:40 | Live: Babar operates the device. Abdul Muizz and a friend (or a judge) order over each other in Hinglish. Slips scribble, then print. One changes their mind; the slip updates. Babar asks "spicy chalega?" and the answer lands on the right slip. |
| 1:40 | Robustness, shown and not claimed: raise the noise slider, watch a "?" flag appear, fix it in one tap. Show the latency panel. |
| 2:10 | Confirm. The Hindi read-back plays, the UPI QR appears, the slip drops onto the spike, then cut to the Hisaab page. |
| 2:40 | Close with the field-test accuracy number, the pilot plan, and: "Take the voice away and there is no product left." |

Nobody touches a keyboard during the demo.

---

## 7. How we win

- **Voice is the product, visibly.** Zero typing in the whole demo.
- **An Indian voice stack, end to end.** Saaras v4 listens, Bulbul speaks the read-back, and the latency panel shows each stage. The build itself was dictated with Wispr Flow, as the hackathon asks.
- **Real-world proof.** Clips from a real counter and a measured accuracy number beat any slide.
- **Failure is designed for.** Flags, one-tap fixes and the noise slider show judges we know where it breaks.
- **It looks like nothing else.** The steel-and-slip theme makes the demo memorable an hour later.

---

## 8. Risks and fallbacks

| Risk | Early warning | Fallback |
|---|---|---|
| Sarvam rate limits or credits run out | 429 errors in rehearsal | Check limits and credits early; keep a second key or the fallback provider |
| Mixed-script transcripts confuse the reducer | Fixture tests fail on Devanagari words | Switch Saaras to `translit` mode, add Devanagari aliases to the menu |
| Diarization too slow on CPU | Over 1 s per step | GPU machine, larger step, cap at 2 to 3 speakers |
| Overlapping speech confuses speakers | Wrong-slip rate over 20% on clips | Demo with slightly staggered speech; move-line and merge fixes |
| LLM latency spikes | Over 1.5 s | Smaller model, shorter prompt, debounce turns |
| Venue network fails | Any drop in rehearsal | Phone hotspot, then replay mode |
| Read-back audio is slow or fails | Over 1 s before audio plays | Cache common phrases; fall back to browser speechSynthesis |

---

## 9. Repo structure

```
ordersuno/
├── web/                     # Vite + React app
│   ├── src/
│   │   ├── components/      # Rail, Slip, Spike, BillSheet...
│   │   ├── pages/           # Counter, Menu, Enroll, Hisaab
│   │   ├── audio/           # AudioWorklet, downsampler
│   │   ├── state/           # Zustand store, socket hook
│   │   ├── mock/            # mockServer.ts, scripted events
│   │   └── styles/          # tokens.css, print.css
├── server/
│   ├── app/
│   │   ├── main.py          # FastAPI, routes, WebSocket
│   │   ├── pipeline/        # vad.py, diarize.py, operator.py, segmenter.py
│   │   ├── asr/             # base.py, sarvam.py, fallback.py
│   │   ├── tts/             # bulbul.py
│   │   ├── reducer/         # prompt.py, reducer.py, pricing.py
│   │   └── models.py
│   └── tests/               # reducer fixtures, pricing tests
├── demo/
│   ├── clips/               # counter recordings, noise track
│   ├── ground_truth.json
│   └── replays/             # saved event streams
└── plan.md
```
