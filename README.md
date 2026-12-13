<div align="center">

<img width="200" height="150" alt="OrderSuno" src="https://github.com/user-attachments/assets/d7f7c844-a808-4b71-8cbb-fb234aabd6ec" />

# OrderSuno

### The order pad that listens.

Customers speak. Slips write themselves. The operator taps once to bill.

**Voice-first order taking for busy Indian counters, built for Hinglish, crosstalk and noise.**

[Run it](#run-it-in-one-command) · [Try it](#try-it) · [How it works](#how-it-works) · [Architecture](docs/ARCHITECTURE.md) · [API](docs/API.md)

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

The operator's whole job becomes: glance, tap **Confirm**, show the UPI QR, tap **Paid**.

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

One recording is a smoke test, not a benchmark. The 49 automated tests cover the edge cases.

## Run it in one command

```bash
python run.py
```

Needs **Python 3.11+**, plus **Node.js** on the first run to build the web app. `run.py` sets up a Python environment in `server/.venv`, installs the packages, builds the app and opens **http://localhost:8000**. Later runs skip whatever is already done and start in seconds. `python run.py --help` lists the options.

1. **First start:** create the shop's owner account (any username, a password of 8+ characters). The owner can add staff accounts later.
2. Tap **Mic chalu karo**. A yellow strip asks the operator to record their voice once (10 seconds, under **Setup → Awaaz**), so their own questions never turn into a customer's slip.
3. Start ordering.

**No API keys, no `.env`, no GPU.** Everything runs locally in basic mode. The speech models (about 600 MB) download on the first start; after that it works offline.

For smart mode, add your keys (both have free tiers), restart, and switch **Smart** on in the top bar:

```bash
cp .env.example .env          # fill in GEMINI_API_KEY and SARVAM_API_KEY
python run.py
```

If a key is missing, the button names it ("Smart mode: GEMINI_API_KEY not set") and that one part stays in basic mode. **The counter never stops taking orders.**

> The mic needs a secure page. `http://localhost` is fine; for a phone on the same Wi-Fi, serve over HTTPS (for example through a tunnel).

## Try it

Say these out loud, with a second person for C2 and a third for C3. The operator line is optional:

> **C1:** "Bhaiya, do kadak chai aur ek bun maska."
> **C2:** "Ek maggi extra cheese."
> **Operator:** "Maggi spicy chalega?"
> **C2:** "Haan, par kam spicy."
> **C1:** "Nahi nahi, teen chai kar do, ek mein cheeni kam."
> **C3:** "Do samoosaa."

You should end up with:

| Slip | Total | What it shows off |
|---|---|---|
| **C1:** 3 Chai kadak *(1 cheeni kam)*, 1 Bun maska | ₹90 | A change of mind updates the same slip; "ek mein" is one of three |
| **C2:** 1 Maggi extra cheese, kam spicy | ₹60 | "Haan, par kam spicy" lands on the Maggi the operator asked about |
| **C3:** `?` 2 samoosaa | ₹30 | Unclear word flagged, never guessed; tap **Samosa?** to fix it |

Then tap **Confirm** on a slip: the bill opens with a UPI QR for that exact amount, paying the shop's UPI ID. Tap **Paid** and watch it tear off onto the spike. **Hisaab** totals the day.

No second or third person around? Play a recording of a counter from a phone held near the mic; it goes through the same pipeline as live voices.

No mic handy? Type the same lines through the API (`POST /api/simulate/utterance`), or run any recording through the full pipeline with `POST /api/simulate/clip`. See [docs/API.md](docs/API.md).

## How it works

```mermaid
flowchart LR
    A["Counter phone<br/>mic → AudioWorklet<br/>16 kHz PCM, 20 ms frames"] -- WebSocket --> B["Silero VAD<br/>turn ends on a 0.6 s pause"]
    B --> C["Voice-change split<br/>two people, no gap"]
    C --> D{"Voice match<br/>CAM++ embeddings"}
    D -- operator --> E["Operator line<br/>kept as context"]
    D -- customer --> F["Speech to text<br/>Saaras v4 or Whisper"]
    F --> G["Order reducer<br/>Gemma 4 E2B (local), Gemini or rules"]
    E -.-> G
    G --> H["Pricing and checks<br/>on the server, from the menu"]
    H -- order.updated --> I["Every screen<br/>slip scribbles, then prints"]
```

Three decisions do most of the work:

1. **The reducer always returns the whole order, never a diff.** Each turn sends the customer's current slip plus their new words and gets the full updated slip back. That makes every update idempotent, easy to debug, and immune to "added twice" bugs.
2. **Every model has a local fallback.** Smart mode swaps in cloud models part by part. If one fails or runs slow, that single turn uses the local version and the screen says why. No key, bad network, rate limit: orders keep flowing.
3. **Models read speech; code handles money.** The LLM never sees a price. The server checks every item against the menu, computes every total, and flags anything it isn't sure about (confidence below 0.75) for a one-tap fix.

The full design, with the trade-offs: **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**. The live event format: **[docs/contract.md](docs/contract.md)**.

## Basic mode and smart mode

The **Smart** switch in the top bar (and in **Setup → Smart**) turns smart mode on or off, and says what is
reading orders right now: **Smart ON · Gemma (local)**, **Smart ON · Gemini** or **Smart OFF · Rules**. The
choice is saved on the server and survives a restart.

| | Basic mode | Smart mode |
|---|---|---|
| **Needs** | nothing | a reader for orders: a local Gemma 4 E2B server, or `GEMINI_API_KEY`; optionally `SARVAM_API_KEY` |
| **Speech to text** | Whisper `small`, on the machine | Sarvam **Saaras v4** in `codemix` mode, menu items sent as keyterms (Whisper if no Sarvam key) |
| **Reading the order** | Rule-based reducer, instant | **Gemma 4 E2B** on this machine (`REDUCER_BACKEND=local`) or **Gemini 3.5 Flash-Lite** (`REDUCER_BACKEND=gemini`), output held to a JSON schema |
| **Who is speaking** | Silero VAD + CAM++ voice embeddings, local ONNX | same |

Each part falls back on its own: a missing Sarvam key just keeps Whisper listening, and a slow or failed
model turn uses the rules for that one turn.

The rule-based reducer is no toy. It passes 33 tests, covering:

- mind changes and cancellations ("rehne do", "hatao", "sab cancel")
- weights ("aadha kilo cheeni", "250 gram")
- Bengali numbers ("dui cha aar tin singara")
- Devanagari input ("दो चाय और एक समोसा")
- the *do = two / do = give* trap
- answers to operator questions

## Reading orders on this machine: Gemma 4 E2B

Smart mode can read orders with **Gemma 4 E2B** served locally by **vLLM**, first the base model, then a
version fine-tuned on OrderSuno's own data, instead of Gemini. The server sends exactly the same prompt, menu
and message either way.

```bash
BASE_MODEL=mlx-community/gemma-4-e2b-it-8bit scripts/local_llm/serve_vllm.sh base   # Mac: vLLM + Metal, port 8001
# in .env: SMART_MODE=true  REDUCER_BACKEND=local  LOCAL_LLM_MODEL=gemma-4-e2b  LOCAL_LLM_TIMEOUT_S=15
```

On an M4 MacBook (16 GB) the 8-bit model reads a turn in about 5–7 s. A GPU server is much faster, and vLLM
batches all the customers at the counter together. Setup, measurements and the fine-tuned model:
**[docs/LOCAL_LLM.md](docs/LOCAL_LLM.md)**.

### Training data and fine-tuning

- **[scripts/data_pipeline/](scripts/data_pipeline/)** builds the training set:
  - 40 shop menus across 12 Indian languages plus Indian English.
  - Multi-turn counter conversations in the Saaras codemix transcript style, covering 21 scenarios
    (corrections, removals, per-unit modifiers, weights, operator questions, crosstalk...).
  - Every turn is checked in code against the same rules the server enforces.
  - Roman (`translit`) and Whisper-style variants, and a test set of whole menus held out from training.
- **[scripts/finetune/](scripts/finetune/)** is a Colab / Kaggle notebook that fine-tunes Gemma 4 E2B with
  Unsloth (LoRA / QLoRA, both of Kaggle's T4s). It scores the model on the held-out menus before and after
  training, and saves an adapter that vLLM serves as `ordersuno-e2b`.

## Staff logins

The counter needs a login. The first account, created on the login screen on first start or from
`OWNER_USERNAME` / `OWNER_PASSWORD`, is the **owner**. The owner sets up the menu, UPI, operator voice and
staff accounts. **Staff** run the counter: slips, bills, hisaab and the Smart switch.

- Passwords are hashed with scrypt.
- Sessions are HttpOnly cookies.
- Repeated wrong passwords lock that username for five minutes.

## The counter screen: steel counter, carbon slips

Every dhaba already runs on objects: a yellow carbon-copy pad, a steel rail for tickets, a spike for paid bills. OrderSuno is built out of exactly those objects, so an operator understands it in one look.

- **Scribble to print.** While a customer talks, their words write onto their slip in blue pen. When the order is understood, the scribble shrinks to one "heard" line and the items stamp in, one by one.
- **Bill in one tap.** Confirm opens the bill with a UPI QR for the exact amount. Paid tears the slip off the rail and drops it onto the spike.
- **Fix without typing.** Tap a `?` chip to accept the suggestion, nudge a quantity, or discard a slip.
- **Hisaab.** The day's sales, order count and best sellers on a ruled khata page.
- **Truck-art clip colours:** marigold, parrot, rani and peacock, one per customer.
- **Tablet or phone.** On a phone, the rail scrolls sideways and the spike becomes a "done" badge. 17 px minimum text and 48 px touch targets throughout, and reduced motion is respected.
- **Setup, once.** Record the operator's voice, edit the menu and the words customers use for each item, set the shop's UPI ID (with a ₹1 test QR to scan first), and switch smart mode on. All saved on the server.
- **Never loses a slip.** If the server drops, the slips stay on screen and it reconnects on its own.

## Tech stack

| Layer | Stack |
|---|---|
| Frontend | React 19, TypeScript, Vite, Tailwind 4, Zustand, Framer Motion, AudioWorklet, installable PWA |
| Backend | Python 3.11, FastAPI, WebSockets, Pydantic v2, SQLite |
| Local AI | sherpa-onnx (Silero VAD, CAM++ speaker embeddings), faster-whisper, Gemma 4 E2B on vLLM (vllm-metal on Apple silicon) |
| Training | Synthetic data pipeline (Python), Unsloth LoRA / QLoRA on Colab or Kaggle |
| Cloud AI | Sarvam Saaras v4, Google Gemini with structured output |
| Run | `python run.py`: one process on one port; FastAPI serves the app, the API and the live audio |

## Repository map

```
ordersuno/
├── run.py                   one command: set up, build, start on port 8000
├── web/                     React app: counter screen, slips, bill, mic, live socket, login
├── server/
│   ├── app/main.py          REST under /api, live audio on /ws/counter
│   ├── app/auth.py, db.py   staff accounts, logins, SQLite
│   ├── app/pipeline/        VAD, voice-change split, speaker matching, audio session
│   ├── app/asr/             Whisper (local) and Saaras (cloud)
│   ├── app/reducer/         rules, Gemini / local Gemma, pricing, transliteration
│   └── tests/               88 tests: reducer, Gemini and local-model contracts, API flow, logins
├── scripts/
│   ├── data_pipeline/       menus → conversations → checks → train/test set → evaluation
│   ├── finetune/            Unsloth notebook for Colab / Kaggle
│   └── local_llm/           serve Gemma 4 E2B with vLLM, smoke test
└── docs/                    architecture, API reference, event contract, local model guide
```

## Develop

```bash
# Backend: run.py with --reload restarts the server on every Python change
python run.py --reload
cd server
.venv/bin/python -m pip install -r requirements-dev.txt   # Windows: .venv\Scripts\python
.venv/bin/python -m pytest                                 # 88 tests, no keys or network needed

# Frontend, in a second terminal
cd web
npm install
npm run dev                                          # http://localhost:5173
```

The dev server proxies `/api` and `/ws` to port 8000. More frontend commands (phone over HTTPS, a stand-in backend) are in [web/README.md](web/README.md).

## Configuration

Everything is optional. Copy [.env.example](.env.example) to `.env`:

| Variable | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | none | Smart order reading ([free key](https://aistudio.google.com/apikey)) |
| `SARVAM_API_KEY` | none | Smart speech to text |
| `SMART_MODE` | `false` | Start in smart mode (once someone flips the Smart switch, the saved choice wins) |
| `REDUCER_BACKEND` | `gemini` | `local` reads orders with Gemma 4 E2B on a vLLM / OpenAI-compatible server |
| `LOCAL_LLM_BASE_URL` | `http://localhost:8001/v1` | Where the local model is served |
| `LOCAL_LLM_MODEL` | `gemma-4-e2b` | `ordersuno-e2b` for the fine-tuned adapter |
| `LOCAL_LLM_TIMEOUT_S` | `8` | Local model deadline before the rules take over (15 on a laptop) |
| `OWNER_USERNAME` / `OWNER_PASSWORD` | none | Create the owner account on first start (otherwise from the login screen) |
| `WHISPER_MODEL` | `small` | Basic-mode speech model: `tiny`, `base`, `small` or `medium` |
| `UPI_VPA` | none | Starting UPI ID for the bill's QR. Usually set in **Setup → UPI** instead; with none, the bill shows a demo QR that can't move money. |
| `SHOP_NAME` | `OrderSuno` | Starting shop name for the bill and the customer's UPI app (also in Setup) |

Tuning knobs for the audio pipeline are listed in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#configuration).

## What's next

- **Streaming transcription,** so the handwriting appears mid-sentence.
- **Move a line between customers, merge two slips:** the backend has both; the screens come next.
- **A labelled field-test set** of real Saaras transcripts, to score Gemini, base Gemma and the fine-tune on
  real speech (`scripts/data_pipeline/05_eval_reducer.py --real`).
- **Fine-tuned Gemma 4 E2B on a GPU server,** so the counter needs no cloud model at all.
- **Hindi and Bengali UI, thermal printer, kitchen display.**

## Team

Built at the **Scalar × Wispr Flow hackathon**, with code and prompts dictated through Wispr Flow.

| | |
|---|---|
| **Abdul Muizz** | Backend: audio pipeline, speaker detection, transcription, order reducer, pricing |
| **Babar** | Frontend: counter screen, motion design, mic capture, bill and UPI, phone layout |

## License

[MIT](LICENSE)
