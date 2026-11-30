# OrderSuno WebSocket contract (frozen)

Endpoint: /ws/counter
Rules: event types use dot.style; all fields use snake_case.
Money and quantities are JSON numbers (rupees, e.g. 42.5), never strings.
Timestamps are ISO 8601 strings.

## Client → server
- Binary frames: PCM16, 16 kHz, mono, 20 ms each
- { "type": "pause" }
- { "type": "resume" }

## Server → client

{ "type": "speaker.new", "customer_id": "C2", "color": "parrot" }
  color is one of: marigold, parrot, rani, peacock

{ "type": "transcript.partial", "customer_id": "C2", "turn_id": "t17",
  "text": "ek maggi extra cheese", "language": "hinglish" }
  Same turn_id → replace the text. New turn_id → new handwriting.

{ "type": "order.updated", "order": Order }
  Always the full order, never a diff.
  Status changes (confirmed, paid, discarded) also arrive as order.updated.
  Frontend: live → on the rail, confirmed/paid → on the spike, discarded → removed.

{ "type": "operator.line", "text": "Maggi spicy chalega?" }

{ "type": "noise.high" }
  Sent when noise stays high with no speech for 10 s.

{ "type": "noise.ok" }
  Sent when noise drops back to normal. Frontend hides the noise banner.

{ "type": "order.stale", "order_id": "o5" }

{ "type": "latency", "stages": { "vad": 28, "diar": 470, "asr": 760, "llm": 880 } }
  Milliseconds, integers.

{ "type": "error", "message": "Transcription failed, retrying" }

## Order
{
  "id": "o5",
  "customer_id": "C2",
  "color": "parrot",
  "lines": [OrderLine],
  "total": 50,
  "status": "live",            // live | confirmed | paid | discarded
  "language": "hinglish",
  "heard": ["ek maggi extra cheese"],
  "updated_at": "2026-11-30T14:05:12Z"
}

## OrderLine
{
  "id": "l1",
  "menu_item_id": "maggi",     // null if not on menu
  "name": "Maggi",             // display name from the menu; heard_as if not on menu
  "unit": "plate",             // piece | cup | plate | kg | gram | packet
  "heard_as": "maggi",
  "quantity": 1,
  "modifiers": ["extra cheese"],
  "per_unit_modifiers": [],    // see below
  "line_total": 50,
  "confidence": 0.92,
  "needs_review": false,
  "suggestion": null           // e.g. "Samosa" when needs_review is true
}

## per_unit_modifiers
Modifiers that apply to only some of the units on a line.
Each entry: { "count": number, "modifiers": [string] }

Example: "teen chai, ek mein cheeni kam"
{ "quantity": 3, "modifiers": [],
  "per_unit_modifiers": [ { "count": 1, "modifiers": ["cheeni kam"] } ] }
Frontend shows: 3 Chai (1 cheeni kam)

## Changes from the first version
- OrderLine: added name and unit
- Added the noise.ok event
- Defined the shape of per_unit_modifiers
