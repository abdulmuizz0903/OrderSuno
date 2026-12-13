# OrderSuno event contract

The live interface between the counter screen and the server: one WebSocket at `/ws/counter`. Audio goes up, events come down. For REST endpoints see [API.md](API.md).

**Conventions**
- Event types use `dot.style`; every field uses `snake_case`.
- Money and quantities are JSON numbers in rupees (`42.5`), never strings.
- Timestamps are ISO 8601 strings.

## Client → server

| Message | Meaning |
|---|---|
| Binary frame | Mic audio: PCM16, 16 kHz, mono, 20 ms (640 bytes) |
| `{ "type": "pause" }` | Stop listening; a half-heard turn is dropped |
| `{ "type": "resume" }` | Start listening again |

## Server → client

### `speaker.new`

A new customer said something orderable. `color` is one of `marigold`, `parrot`, `rani`, `peacock`.

```json
{ "type": "speaker.new", "customer_id": "C2", "color": "parrot" }
```

### `transcript.partial`

What a customer said, shown as handwriting on their slip. Same `turn_id`: replace the text. New `turn_id`: new handwriting.

```json
{ "type": "transcript.partial", "customer_id": "C2", "turn_id": "t17",
  "text": "एक maggi extra cheese", "language": "hindi" }
```

### `order.updated`

Always the **full** order, never a diff. Status changes arrive this way too.

```json
{ "type": "order.updated", "order": { "…": "an Order, below" } }
```

The screen places an order by its status:

| Status | Where it goes |
|---|---|
| `live` | Hangs on the rail and keeps updating |
| `confirmed` | Stays on the rail as a bill, waiting for payment |
| `paid` | Torn off onto the spike |
| `discarded` | Removed |

### Everything else

| Event | When |
|---|---|
| `{ "type": "operator.line", "text": "Maggi spicy chalega?" }` | The operator spoke |
| `{ "type": "noise.high" }` | Loud non-speech for 10 s; the screen shows the noise banner |
| `{ "type": "noise.ok" }` | Quiet again; the banner hides |
| `{ "type": "order.stale", "order_id": "o5" }` | A live slip untouched for 120 s ("Customer chala gaya?") |
| `{ "type": "latency", "stages": { "vad": 28, "diar": 470, "asr": 760, "llm": 880 } }` | Per-turn timings, integer milliseconds |
| `{ "type": "error", "message": "Transcription failed, retrying" }` | Something failed or fell back, in words an operator can act on |

On connect, the server first replays the current state, so a reload never loses a slip.

## Order

```jsonc
{
  "id": "o5",
  "customer_id": "C2",
  "color": "parrot",
  "lines": [ /* OrderLine */ ],
  "total": 50,
  "status": "live",              // live | confirmed | paid | discarded
  "language": "hindi",           // a Language, below
  "heard": ["एक maggi extra cheese"],
  "updated_at": "2026-11-30T14:05:12Z"
}
```

`language` is one of `hindi`, `bengali`, `marathi`, `tamil`, `telugu`, `kannada`, `malayalam`, `gujarati`, `punjabi`, `odia`, `assamese`, `urdu`, `english`. It follows the transcript's script: the Indic script with the most letters decides (Devanagari is hindi or marathi, Bengali script is bengali or assamese, Arabic script is urdu), and a transcript with no Indic script is `english`.

## OrderLine

```jsonc
{
  "id": "l1",                    // l1, l2... per order, never reused: after l2 is removed the next new line is l3
  "menu_item_id": "maggi",       // null when not on the menu
  "name": "Maggi",               // the menu's name; what was heard if not on the menu
  "unit": "plate",               // piece | cup | plate | kg | gram | packet
  "heard_as": "maggi",
  "quantity": 1,
  "modifiers": ["extra cheese"],
  "per_unit_modifiers": [],      // see below
  "line_total": 60,              // computed by the server from the menu
  "confidence": 0.92,
  "needs_review": false,         // true below 0.75 confidence, or not on the menu
  "suggestion": null,            // e.g. "Samosa" for a flagged "samoosaa"
  "translated": false            // said in another language or word ("காபி", "tea") and matched to this item; heard_as has their word
}
```

## per_unit_modifiers

Modifiers that apply to only some of the units on a line. Each entry is `{ "count": number, "modifiers": [string] }`.

"Teen chai, ek mein cheeni kam":

```json
{ "quantity": 3, "modifiers": [],
  "per_unit_modifiers": [ { "count": 1, "modifiers": ["cheeni kam"] } ] }
```

The slip shows: **3 Chai** (1 cheeni kam)
