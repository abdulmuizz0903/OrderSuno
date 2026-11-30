# OrderSuno

Voice-first order taking for busy Indian counters. Customers speak, slips write themselves, the operator confirms and bills.

Two people order over each other in Hinglish, one changes their mind, and the screen shows two correct, priced slips that the operator bills with one tap.

## Run it

```bash
docker compose up --build
```

Open **http://localhost:3000**, tap **Mic chalu karo**, and order something: "do kadak chai aur ek bun maska".

No keys and no `.env` are needed. The first build downloads the local speech models (about 600 MB) into the image.

The mic needs a secure page: `http://localhost` works. To use a phone on the same Wi-Fi, serve the app over HTTPS (for example with a tunnel).

## Basic and smart mode

| Part | Basic mode (no keys) | Smart mode |
|---|---|---|
| Speech to text | Whisper `small`, on this machine | Sarvam Saaras v4, `codemix` (`SARVAM_API_KEY`) |
| Reading the order | Rule-based Hinglish reducer | Gemini `gemini-3.5-flash-lite`, structured JSON (`GEMINI_API_KEY`) |
| Read-back voice | Browser `speechSynthesis` | Sarvam Bulbul (`SARVAM_API_KEY`) |
| Who is speaking | Silero VAD + CAM++ voice embeddings, local | same |

Turn smart mode on with the **Smart** button in the top bar. If a key is missing, the button says so ("Smart mode: GEMINI_API_KEY not set") and that part keeps running in basic mode. If a smart provider fails mid-order, that turn falls back to basic and the screen shows an error, so the counter never stops.

To set keys, copy `.env.example` to `.env` and fill them in. A Gemini key is free from [Google AI Studio](https://aistudio.google.com/apikey).

## How a turn works

```
mic → 20 ms PCM16 frames ─ws─▶ VAD (turn closes after a 0.6 s pause or 8 s)
     → split where the voice changes (two people with no gap between them)
     → voice embedding → operator (enrolled) | known customer | new customer
     → transcription (Whisper or Saaras) → reducer (rules or Gemini)
     → server-side pricing → order.updated to every screen
```

- **The latest quantity wins.** "nahi nahi, teen chai kar do" updates the same slip; it never adds a duplicate.
- **Per-unit modifiers.** "teen chai, ek mein cheeni kam" becomes `3 Chai (1 cheeni kam)`.
- **The operator's questions are context.** After "Maggi spicy chalega?", a "haan, par kam spicy" lands on that Maggi.
- **Unclear items are flagged, never guessed.** "do samoosaa" becomes a `?` line with a one-tap "Samosa?" chip.
- **The LLM never does arithmetic.** Every rupee is computed from the menu on the server.

The event contract is in [docs/contract.md](docs/contract.md) and the full plan is in [docs/plan.md](docs/plan.md).

## Backend API

REST lives under `/api`; the live socket is `/ws/counter`. Interactive docs are at `/docs` when you run the server directly.

| Method | Path | Purpose |
|---|---|---|
| GET / PUT | `/api/settings` | Basic or smart mode, which keys are missing |
| GET / PUT | `/api/menu` | Read or replace the menu |
| POST / DELETE | `/api/operator/enroll` | Enroll the operator's voice (10 s, any audio format) |
| POST | `/api/orders/{id}/confirm` | Lock the slip, returns read-back text |
| POST | `/api/orders/{id}/paid` | Mark paid, write to the Hisaab log |
| POST | `/api/orders/{id}/discard` | Drop the slip |
| POST | `/api/orders/{id}/keep` | Keep a stale slip |
| PATCH | `/api/orders/{id}/lines/{line_id}` | Edit, accept a suggestion, move to another customer, remove |
| POST | `/api/orders/merge` | Merge two slips |
| GET | `/api/hisaab?date=` | Day summary: sales, orders, top items, edit rate |
| POST | `/api/tts` | Read-back MP3 (503 in basic mode: the browser speaks) |
| POST | `/api/simulate/utterance` | Type what a customer said (same reducer as live speech) |
| POST | `/api/simulate/operator` | Type what the operator said |
| POST | `/api/simulate/clip` | Run a recording through the full audio pipeline |
| GET / POST | `/api/replays` | Save the event stream since the last reset, for replay mode |
| POST | `/api/reset` | Fresh counter for the next demo run |

Saved replays are `[{at, event}]`, the same shape as the frontend's mock script, so `startMockServer(replay)` plays them back.

## Develop

Backend (Python 3.11+):

```bash
cd server
python -m venv .venv && .venv/Scripts/activate    # or source .venv/bin/activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000
pytest
```

Frontend:

```bash
cd web
npm install
npm run dev        # proxies /api and /ws to localhost:8000
```

Open `http://localhost:5173`. Add `?mock=1` to play the scripted demo without a backend.
