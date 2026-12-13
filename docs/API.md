# OrderSuno API

Base URL: the app's origin. `python run.py` serves the app, the API and the live audio on port 8000; in frontend development, Vite (port 5173) proxies to it.

- **REST** lives under `/api`. Errors are `{ "detail": "what happened" }` with a matching status code.
- **Live audio and events** use one WebSocket at `/ws/counter`.
- **Login:** every `/api` route except `/api/health` and `/api/auth/*` needs a login, and so does the socket. The login is an HttpOnly cookie (`ordersuno_session`) set by `/api/auth/login`; scripts may send the same token as `Authorization: Bearer <token>`. Without one: `401`. Routes marked **owner** answer `403` to staff.
- **Interactive docs:** with `python run.py` running, FastAPI serves Swagger UI at http://localhost:8000/docs.

## WebSocket: `/ws/counter`

The full event contract is in [contract.md](contract.md). In short:

**Client → server**
- Binary frames: PCM16, 16 kHz, mono, 20 ms (640 bytes) each.
- `{ "type": "pause" }` and `{ "type": "resume" }`. While paused, audio is dropped and a half-heard turn is discarded.

**Server → client**

| Event | When |
|---|---|
| `speaker.new` | A new customer said something orderable. Carries their clip colour. |
| `transcript.partial` | What a customer said, as the slip's handwriting. |
| `order.updated` | The full order, after every change: speech, confirm, paid, discard, edit. |
| `operator.line` | What the operator said. |
| `noise.high` / `noise.ok` | Loud non-speech for 10 s / back to quiet. |
| `order.stale` | A live slip untouched for 120 s. |
| `latency` | Per-turn stage timings in ms: `vad`, `diar`, `asr`, `llm`. |
| `error` | Something fell back or failed, in words an operator can act on. |

**Not logged in:** the server accepts, then closes with code `4401`; the browser shows the login screen instead of retrying.

**On connect**, the server first replays the current state (`speaker.new` for each customer, `order.updated` for each slip, the last `operator.line`, plus any `noise.high` and `order.stale`), so the screen rebuilds itself after a reload.

## Accounts

| Route | Who | What |
|---|---|---|
| `GET /api/auth/status` | anyone | `{ needs_setup, user, welcome }`. `needs_setup` is true while the shop has no accounts; `user` is who this device is logged in as, or `null`; `welcome` is true for the owner of a brand-new shop (no orders yet, welcome not finished), so the app shows the first-run flow. |
| `POST /api/welcome/done` | owner | The owner finished or skipped the welcome flow; `welcome` stays false from then on. |
| `POST /api/auth/setup` | first start only | `{ username, password }` makes the **owner** and logs in. `409` once any account exists. |
| `POST /api/auth/login` | anyone | `{ username, password }` → `{ user }` and the cookie. `401` wrong details; `429` after 5 wrong passwords in 5 minutes. |
| `POST /api/auth/logout` | anyone | Ends this device's login. |
| `PUT /api/auth/password` | logged in | `{ current_password, new_password }`. Logs out every other device. `403` if the current password is wrong. |
| `GET /api/users` · `POST /api/users` | owner | List accounts; make one: `{ username, password, role: "staff" \| "owner" }`. |
| `PUT /api/users/{id}/password` | owner | `{ password }`: a new password for someone who forgot theirs; logs them out everywhere. |
| `DELETE /api/users/{id}` | owner | Not yourself, and never the last owner. |

Usernames: 2 to 32 letters, digits, `.`, `-`, `_`, case-insensitive. Passwords: at least 8 characters, stored as scrypt hashes.

**Owner only:** `PUT /api/menu`, `PUT /api/shop`, `POST`/`DELETE /api/operator/enroll`, `POST /api/reset`, and the user routes above. Staff can do everything else: slips, bills, hisaab, past accounts.

## Health and what runs where

### `GET /api/health`

```json
{ "ok": true, "whisper_ready": true, "whisper_error": null, "vad": true, "speaker": true }
```

### `GET /api/settings`

What each part of the pipeline runs on. There is no switch: each cloud part is used whenever its key is set.

```json
{
  "missing_keys": ["GEMINI_API_KEY"],
  "message": "GEMINI_API_KEY not set",
  "components": {
    "transcription": { "active": "Sarvam saaras:v4", "smart": true, "key": "SARVAM_API_KEY", "key_set": true, "missing_key": null },
    "reducer": { "active": "Rule-based (local)", "smart": false, "key": "GEMINI_API_KEY", "key_set": false, "missing_key": "GEMINI_API_KEY" },
    "read_back": { "active": "Sarvam bulbul:v3", "smart": true, "key": "SARVAM_API_KEY", "key_set": true, "missing_key": null },
    "diarization": { "active": "Silero VAD + CAM++ voice embeddings (local)", "smart": false, "key": null, "key_set": true, "missing_key": null }
  },
  "reducer": { "backend": "rules", "label": "Rules" },
  "whisper_ready": true,
  "shop": { "upi_vpa": "sharmachai@okaxis", "shop_name": "Sharma Chai" }
}
```

- `message` is ready to show as is; it is `null` when nothing is missing.
- `reducer` says what reads orders: `gemini`, `local` (a local model such as Gemma, `label` "Gemma (local)"),
  or `rules` when no reader is configured. Even with a reader, the rules read a turn when it times out or
  fails, and for 60 seconds after a timeout or rate limit; each time the screen gets an `error` event.
- Keys themselves are never sent, only whether they are set.

## Menu

### `GET /api/menu` · `PUT /api/menu`

```json
{
  "items": [
    {
      "id": "maggi", "name": "Maggi", "price": 50, "unit": "plate",
      "aliases": ["maggi", "maggie", "noodles", "मैगी"],
      "modifiers": ["extra cheese", "spicy", "kam spicy"],
      "modifier_prices": { "extra cheese": 10 }
    }
  ]
}
```

- `unit` is one of `piece`, `cup`, `plate`, `kg`, `gram`, `packet`.
- Item ids must be unique.
- `PUT` replaces the whole menu and saves it; new aliases take effect on the next turn, including as transcription keyterms.

### `GET /api/menu/presets` · `POST /api/menu/presets/{id}`

Ready-made menus a new shop can start from, offered in the welcome flow: `chai-stall` (the default), `dhaba`, `south-indian` and `chaat`. `GET` returns `[{ "id": "south-indian", "count": 10, "sample": ["Idli", "Masala dosa", …] }]`. `POST` (owner) replaces the menu with that preset and returns it, like `PUT /api/menu`. Prices are typical starting prices for the owner to edit; every item carries the words customers use, in local scripts too.

## Operator voice

| Request | Result |
|---|---|
| `POST /api/operator/enroll` | Enroll the operator from about 10 s of speech (at least 3 s). Send a multipart `file` in any common format (wav, webm/opus, mp3, ogg) or a raw PCM16 16 kHz body. Returns `{ "enrolled": true, "seconds": 10.2 }`. |
| `GET /api/operator` | `{ "enrolled": true }` |
| `DELETE /api/operator/enroll` | Forget the operator's voice. |

- Only the voiced parts of the recording are used, so pauses don't blur the voice print. Under 3 s of actual speech is rejected with a 422 that says so.
- The voice is saved in the data folder, so it survives a restart.
- After enrollment, the operator's turns become `operator.line` events and context for the reducer; they never make a slip.

## Shop (bill and UPI QR)

### `GET /api/shop` · `PUT /api/shop`

```json
{ "upi_vpa": "sharmachai@okaxis", "shop_name": "Sharma Chai" }
```

- Every bill's QR is `upi://pay?pa=<upi_vpa>&pn=<shop_name>&am=<bill total>&cu=INR`, so the customer's UPI app opens with the shop and exact amount filled in.
- `upi_vpa` must look like `name@handle`, or be empty. Empty means the bill shows a demo QR that can't move money.
- Saved in the data folder. `UPI_VPA` and `SHOP_NAME` in the environment are only the starting values.

## Orders

| Request | Result |
|---|---|
| `GET /api/orders` | Every order, any status. |
| `POST /api/orders/{id}/confirm` | Locks the slip. 409 if it is empty, already paid or discarded, or still has a `needs_review` line (the message names them). |
| `POST /api/orders/{id}/paid` | Marks it paid and writes it to the Hisaab log. Calling it twice is safe. 409 while a line still `needs_review`. |
| `POST /api/orders/{id}/discard` | Drops the slip. |
| `POST /api/orders/{id}/keep` | The answer to "Customer chala gaya?": clears the stale flag. |

`confirm` returns the read-back text as well as the order:

```json
{
  "order": { "id": "o1", "status": "confirmed", "total": 90, "...": "..." },
  "read_back": { "text": "Teen Chai kadak, ek Bun maska. Total 90 rupaye.", "language": "hindi" }
}
```

The others return `{ "order": … }`. Every change is also broadcast as `order.updated`.

### `GET /api/orders/history?date=YYYY-MM-DD&status=paid`

The saved record of a day's orders (default today, any status unless `status` is given), newest first. Every order is written to the database each time it changes, so this survives restarts and `POST /api/reset`.

```json
[{ "uid": "9f2c…", "order": { …the full order… }, "edited": false,
   "created_at": "2026-12-13T08:19:02", "confirmed_at": "…", "paid_at": "…", "discarded_at": null,
   "events": [{ "at": "…", "status": "confirmed", "total": 40, "by": "ramu" },
              { "at": "…", "status": "paid", "total": 40, "by": "ramu" }] }]
```

Order ids like `o1` restart with the counter; `uid` is unique forever.

### `PATCH /api/orders/{id}/lines/{line_id}`

Send only the fields you want to change:

| Field | Effect |
|---|---|
| `accept_suggestion: true` | The one-tap fix: the line becomes its suggested menu item. |
| `menu_item_id: "samosa"` | Point the line at a different menu item. |
| `quantity: 3` | Set the quantity; `0` removes the line. |
| `modifiers: ["kadak"]` | Replace the line's modifiers. |
| `per_unit_modifiers: [{ "count": 1, "modifiers": ["cheeni kam"] }]` | Replace the per-unit modifiers. |
| `move_to_customer: "C2"` | Move the line to that customer's live slip (created if needed). |
| `remove: true` | Delete the line. |

- **Returns** `{ "orders": [ … ] }`: the changed order, plus the receiving order on a move.
- **Edit rate:** any edit marks the order as operator-corrected, which feeds the Hisaab edit rate.

### `POST /api/orders/merge`

Body: `{ "from_order_id": "o2", "into_order_id": "o1" }`.

- Moves every line into the target. The same item with the same modifiers sums its quantity.
- The source slip is discarded.
- Returns `{ "orders": [source, target] }`.

## Hisaab and read-back

### `GET /api/hisaab?date=YYYY-MM-DD`

The day's paid orders (default: today).

```json
{
  "date": "2026-11-30",
  "total_sales": 90, "order_count": 1, "average_order": 90,
  "top_items": [{ "name": "Chai", "unit": "cup", "quantity": 3, "sales": 60 }],
  "items": ["…every item, by sales…"],
  "edited_orders": 0, "edit_rate": 0,
  "by_hour": [{ "hour": "14", "sales": 90 }]
}
```

`edit_rate` is the share of orders the operator had to fix: the product's accuracy number.

### `GET /api/hisaab/days?limit=90`

Every day that has orders, newest first (`limit` 1–1000). The web app's past-accounts page (`?view=khata`) lists these and opens each day with `GET /api/hisaab?date=` and `GET /api/orders/history?date=`.

```json
[{ "date": "2026-12-13", "orders": 12, "paid": 10, "sales": 1450, "discarded": 1, "open": 1 }]
```

`sales` counts paid orders only; `open` is slips still live or confirmed.

### `POST /api/tts`

Body: `{ "text": "Teen Chai. Total 60 rupaye.", "language": "hindi" }`. `language` is an Order's language (see [contract.md](contract.md)), default `hindi`. Assamese is read in the Bengali voice and Urdu in the Hindi voice; the old value `hinglish` still means Hindi.

| Status | Meaning |
|---|---|
| `200` | MP3 audio (`audio/mpeg`) from Sarvam Bulbul. |
| `503` | `{ "detail": "SARVAM_API_KEY not set", "fallback": "browser" }`: no Sarvam key, so speak it in the browser. |
| `502` | Bulbul failed; same `fallback: browser`. |

## Testing tools

| Request | What it does |
|---|---|
| `POST /api/simulate/utterance` | Body `{ "text": "do chai", "customer_id": "C1" }`. Runs the text through the same reducer as live speech; omit `customer_id` to start a new customer. Returns `{ "order", "reducer": "rules"\|"gemini"\|"local", "llm_ms" }`. Same fallback as live speech: `rules` when Gemini timed out, is resting or has no key. |
| `POST /api/simulate/operator` | Body `{ "text": "Maggi spicy chalega?" }`. As if the operator said it. |
| `POST /api/simulate/clip` | Multipart `file`: any recording, through the **full** audio pipeline (VAD, voice split, speakers, transcription, reducer). Query `realtime=true` plays it at speaking speed; `wait=true` returns after the last slip. Returns `{ "seconds", "done" }`. |
| `POST /api/reset` | A fresh counter: slips, customers and voices in memory are cleared; the menu, operator voice and saved orders stay. `?clear_hisaab=true` also deletes **every saved order, from every day** (not just today); there is no undo. |
| `POST /api/replays` | Body `{ "name": "good-run" }`. Saves every event since the last reset as `[{ "at": ms, "event": … }]`. |
| `GET /api/replays` | Saved replay names. |
| `GET /api/replays/{name}` | One replay. Same shape as the frontend's mock script, so `startMockServer(replay)` plays it. |

Run the field recording end to end from a shell:

```bash
# Log in once; the session cookie goes in cookies.txt (use the owner account: reset is owner-only)
curl -c cookies.txt -H "Content-Type: application/json" -d '{"username":"owner","password":"your-password"}' localhost:8000/api/auth/login
curl -b cookies.txt -X POST "localhost:8000/api/reset"
curl -b cookies.txt -X POST "localhost:8000/api/simulate/clip?wait=true" -F "file=@counter-clip.mp3"
curl -b cookies.txt localhost:8000/api/orders
```
