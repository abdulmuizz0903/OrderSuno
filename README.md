<div align="center">
    
<img width="200" height="150" alt="image" src="https://github.com/user-attachments/assets/d7f7c844-a808-4b71-8cbb-fb234aabd6ec" />

    
# OrderSuno

### The order pad that listens.

Customers speak. Slips write themselves. The operator taps once to bill.

**Voice-first order taking for busy Indian counters, built for Hinglish, crosstalk and noise.**

[Run it](#run-it-in-one-command) · [How it works](#how-it-works) · [Architecture](docs/ARCHITECTURE.md) · [API](docs/API.md) · [Demo runbook](docs/DEMO.md)

</div>

---

## The problem

Walk up to any chai stall, dhaba or canteen at 1 pm. Three people order at once:

> "Bhaiya teen samose aur teen chai." "Mere liye do parathe aur do coffee." "Bhaiya, chaar samose kar dijiye." "Meri ek coffee cheeni ke bagair."

The person behind the counter is the entire order system, and that system runs on memory. Orders get lost, quantities drift, the customer who changed their mind gets the old order, and the evening hisaab never adds up.

Ordering apps and POS screens don't fix this. They need someone to type, and at a counter in rush hour nobody has a free hand or a spare second.

## What OrderSuno does

Put a phone on the counter. OrderSuno listens to the whole counter and keeps **one live slip per customer**:

- **Tells customers apart by voice.** Two people with no pause between them still get two slips.
- **Understands how people actually order:** Hinglish, Devanagari, Bengali numbers, and the "do" trap: *do chai* is two teas, *chai do* is "give me tea".
- **Follows a change of mind.** "Nahi nahi, chaar samose kar dijiye" updates the existing slip. It never adds a duplicate.
- **Understands "only some of them".** "Teen chai, ek mein cheeni kam" becomes `3 Chai (1 cheeni kam)`.
- **Uses the operator's questions as context.** After "Maggi spicy chalega?", the answer "haan, par kam spicy" lands on that Maggi.
- **Never guesses.** An unclear item gets a red `?` and a one-tap fix ("Samosa?"). Anything not on the menu is flagged, never invented.
- **Never lets the LLM do maths.** The server computes every rupee from the menu.

The operator's whole job becomes: glance, tap **Confirm**, hear the read-back, take payment.

## Tested on a real counter recording

Three people ordering over each other in Hinglish: 17 seconds, 5 turns, one change of mind, one "only some of them". From the raw audio, OrderSuno produced:

| Customer | What they said | Slip |
|---|---|---|
| **C1** | "Bhaiya teen samose aur teen chai kar dijiye" … later … "chaar samose kar dijiye" | 4 Samosa, 3 Chai · **₹120** |
| **C2** | "Mere liye do parathe aur do coffee" … later … "meri ek coffee cheeni ke bagair" | 2 Paratha, 2 Coffee *(1 bina cheeni)* · **₹140** |
| **C3** | "Beta mere liye ek fried rice aur ek coke le aana" | 1 Fried rice, 1 Coke · **₹120** |

All three slips were correct in both modes:

- **Close turns:** C1 and C2 spoke 0.4 s apart and still got separate slips.
- **Change of mind:** C1's "chaar" updated the existing samosa line.
- **Partial modifier:** C2's "cheeni ke bagair" applied to one coffee, not both.

| Stage, measured on that run | Basic mode (no keys, CPU) | Smart mode (Sarvam + Gemini) |
|---|---|---|
| Speech detection, whole 17 s clip | 0.19 s | 0.19 s |
| Who is speaking, per turn | 0.05 – 0.8 s | 0.05 – 0.8 s |
| Speech to text, per turn | 3 – 5 s (Whisper small) | **0.3 – 1.3 s** (Saaras v4) |
| Reading the order, per turn | **under 15 ms** (rules) | 1.4 – 1.9 s (Gemini Flash-Lite) |
| Spoken read-back | browser voice | 1.2 s (Bulbul) |

One recording is a smoke test, not a benchmark. The 46 automated tests cover the edge cases.

## Run it in one command

```bash
docker compose up --build
```

Open **http://localhost:3000**, tap **Mic chalu karo**, and order: *"do kadak chai aur ek bun maska"*.

**No API keys, no `.env`, no GPU.** Everything runs locally in basic mode. The first build bakes about 600 MB of speech models into the image, so after that it works offline.

For smart mode, add your keys (both have free tiers) and press **Smart** in the top bar:

```bash
cp .env.example .env          # fill in GEMINI_API_KEY and SARVAM_API_KEY
docker compose up -d --force-recreate
```

If a key is missing, the button names it ("Smart mode: GEMINI_API_KEY not set") and that one part stays in basic mode. **The counter never stops taking orders.**

> The mic needs a secure page. `http://localhost` is fine; for a phone on the same Wi-Fi, serve over HTTPS (for example through a tunnel).

## How it works

```mermaid
flowchart LR
    A["Counter phone<br/>mic → AudioWorklet<br/>16 kHz PCM, 20 ms frames"] -- WebSocket --> B["Silero VAD<br/>turn ends on a 0.6 s pause"]
    B --> C["Voice-change split<br/>two people, no gap"]
    C --> D{"Voice match<br/>CAM++ embeddings"}
    D -- operator --> E["Operator line<br/>kept as context"]
    D -- customer --> F["Speech to text<br/>Saaras v4 or Whisper"]
    F --> G["Order reducer<br/>Gemini or rules"]
    E -.-> G
    G --> H["Pricing and checks<br/>on the server, from the menu"]
    H -- order.updated --> I["Every screen<br/>slip scribbles, then prints"]
```

Three decisions do most of the work:

1. **The reducer always returns the whole order, never a diff.** Each turn sends the customer's current slip plus their new words and gets the full updated slip back. That makes every update idempotent, easy to debug, and immune to "added twice" bugs.
2. **Every model has a local fallback.** Smart mode swaps in cloud models part by part. If one fails or runs slow, that single turn uses the local version and the screen says why. No key, bad network, rate limit: orders keep flowing.
3. **Models read speech; code handles money.** The LLM never sees a price. The server checks every item against the menu, computes every total, and flags anything it isn't sure about (confidence below 0.75) for a one-tap fix.

The full design, with the trade-offs: **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**.

## Basic mode and smart mode

| | Basic mode | Smart mode |
|---|---|---|
| **Needs** | nothing | `SARVAM_API_KEY`, `GEMINI_API_KEY` |
| **Speech to text** | Whisper `small`, on the machine | Sarvam **Saaras v4** in `codemix` mode, menu items sent as keyterms |
| **Reading the order** | Rule-based Hinglish reducer | **Gemini 3.5 Flash-Lite**, output held to a JSON schema |
| **Read-back voice** | Browser speech | Sarvam **Bulbul** |
| **Who is speaking** | Silero VAD + CAM++ voice embeddings, local ONNX | same |

The rule-based reducer is no toy. It passes 33 tests, covering:

- mind changes and cancellations ("rehne do", "hatao", "sab cancel")
- weights ("aadha kilo cheeni", "250 gram")
- Bengali numbers ("dui cha aar tin singara")
- Devanagari input ("दो चाय और एक समोसा")
- the *do = two / do = give* trap
- answers to operator questions

## The interface: steel counter, carbon slips

Every dhaba already runs on objects: a yellow carbon-copy pad, a steel rail for tickets, a spike for paid bills. OrderSuno is built out of exactly those objects, so an operator understands it in one look.

- **Scribble to print.** While a customer talks, their words write onto their slip in blue pen. When the order is understood, the scribble shrinks to one "heard" line and the items stamp in.
- **Confirm tears the slip off the rail** and drops it onto the bill spike.
- **Truck-art clip colours:** marigold, parrot, rani and peacock, one per customer.
- **Built to read at arm's length:** 17 px minimum text, 48 px touch targets, reduced motion respected.

## Tech stack

| Layer | Stack |
|---|---|
| Frontend | React 19, TypeScript, Vite, Tailwind 4, Zustand, Framer Motion, AudioWorklet |
| Backend | Python 3.11, FastAPI, WebSockets, Pydantic v2, SQLite |
| Local AI | sherpa-onnx (Silero VAD, CAM++ speaker embeddings), faster-whisper |
| Cloud AI | Sarvam Saaras v4 and Bulbul, Google Gemini with structured output |
| Ship | Docker Compose; nginx serves the app and proxies `/api` and `/ws` |

## Repository map

```
ordersuno/
├── docker-compose.yml       one command, port 3000
├── web/                     React app: counter screen, slips, mic, live socket
├── server/
│   ├── app/main.py          REST under /api, live audio on /ws/counter
│   ├── app/pipeline/        VAD, voice-change split, speaker matching, audio session
│   ├── app/asr/             Whisper (local) and Saaras (cloud)
│   ├── app/reducer/         rules, Gemini, pricing, transliteration
│   └── tests/               46 tests: reducer, Gemini contract, API flow
└── docs/                    plan, event contract, architecture, API, demo runbook
```

## Develop

```bash
# Backend
cd server
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
uvicorn app.main:app --reload --port 8000
pytest                                               # 46 tests, no keys or network needed

# Frontend, in a second terminal
cd web
npm install
npm run dev                                          # http://localhost:5173
```

The dev server proxies `/api` and `/ws` to port 8000.

- Add `?mock=1` to the URL to play a scripted counter scene with no backend.
- No mic? `POST /api/simulate/clip` runs any recording through the full pipeline. See [docs/API.md](docs/API.md).

## What's next

- **Bill sheet with UPI QR, and the Hisaab day screen.** The backend endpoints already exist.
- **Move a line between customers, merge two slips.** Also ready in the backend.
- **Streaming transcription,** so the handwriting appears mid-sentence.
- **Hindi and Bengali UI, thermal printer, kitchen display.**

## Team

Built at the **Scalar × Wispr Flow hackathon**, with code and prompts dictated through Wispr Flow.

| | |
|---|---|
| **Abdul Muizz** | Backend: audio pipeline, speaker detection, transcription, order reducer, pricing |
| **Babar** | Frontend: counter screen, motion design, mic capture, demo video |

## License

[MIT](LICENSE)
