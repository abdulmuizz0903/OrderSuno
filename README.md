<div align="center">

<img width="200" height="150" alt="OrderSuno" src="https://github.com/user-attachments/assets/d7f7c844-a808-4b71-8cbb-fb234aabd6ec" />

# OrderSuno

### The order pad that listens.

Customers speak. Slips write themselves. The operator taps once to bill.

**Voice-first order taking for busy Indian counters, built for Hinglish, crosstalk and noise.**

[Run it](#run-it-in-one-command) · [Try it](#try-it) · [How it works](#how-it-works) · [The problem](docs/PROBLEMS.md) · [Architecture](docs/ARCHITECTURE.md) · [API](docs/API.md)

</div>

> **This is the `render` branch: the online preview.** It runs the real app on a free shared server, with a few limits: no offline speech recognition, no logins (every visitor gets a private counter), records reset when the server restarts, and it's slower. For the full app, run it on your own device from `main` with `python run.py`. What's different and how to deploy it: [docs/DEPLOY.md](docs/DEPLOY.md).

---

## The problem

India runs on counters: chai stalls, dhabas, canteens, sweet shops. Walk up to one at 1 pm. Three people order at once:

> "Bhaiya teen samose aur teen chai." "Mere liye do parathe aur do coffee." "Bhaiya, chaar samose kar dijiye." "Meri ek coffee cheeni ke bagair."

The person behind the counter is the entire order system, and that system runs on memory. Everyone pays when it breaks:

- **Customers** get the wrong order, or the one from before they changed their mind, and anyone who doesn't speak the operator's language struggles to order at all.
- **Operators** juggle five changing orders in their head with their hands full.
- **Kitchens** work from shouts across a noisy room.
- **Owners** have no record of what was ordered, only what's in the cash drawer, so leakage is invisible and the evening hisaab never adds up.

POS screens and ordering apps don't fix this. A POS needs someone to type, and at rush hour nobody has a free hand. An ordering app needs every customer to change how they order. **The full case, problem by problem: [docs/PROBLEMS.md](docs/PROBLEMS.md).**

## What OrderSuno does

Put a phone on the counter. OrderSuno listens to the whole counter and keeps **one live slip per customer**:

- **Tells customers apart by voice.** Two people with no pause between them still get two slips. A customer who comes back after paying gets a fresh slip, never their old bill.
- **Understands how people actually order:** Hinglish, Devanagari, Bengali numbers, and the "do" trap: *do chai* is two teas, *chai do* is "give me tea".
- **Takes orders in the customer's own language.** "இரண்டு காபி" becomes 2 Coffee, with a small **Anuvaad · காபி** tag so the operator can check the match.
- **Follows a change of mind.** "Nahi nahi, chaar samose kar dijiye" updates the existing slip. It never adds a duplicate.
- **Understands "only some of them".** "Teen chai, ek mein cheeni kam" becomes `3 Chai (1 cheeni kam)`.
- **Uses the operator's questions as context.** After "Maggi spicy chalega?", the answer "haan, par kam spicy" lands on that Maggi.
- **Never guesses, never bills a guess.** An unclear or off-menu item gets a red `?`, costs ₹0, and keeps its whole name ("paneer tikka"). One tap fixes it (**Samosa?**) or removes it (**Hatao**), and the slip can't be billed until every `?` is settled.
- **Never lets the LLM do maths.** The server computes every rupee from the menu.
- **Keeps the books.** Every order is saved the moment it changes. **Hisaab** shows today; **Purana hisaab** shows any earlier day, with every order, who handled it, and a CSV for Excel.

The operator's whole job becomes: glance, tap **Confirm**, show the UPI QR, tap **Paid**. **Nobody changes how they work:** customers order the way they always have.

### What shops get for free

Once every order is captured, a lot comes with it that a counter has never had:

- **Leakage becomes visible:** every order is recorded with who confirmed and who billed it.
- **A sales history:** every day, every order, exportable to Excel, the record a lender or accountant asks for.
- **Know what sells:** best sellers and average bill on screen, sales by hour in the records.
- **A built-in accuracy score:** the share of orders the operator had to correct, day by day.
- **Customers welcome in any language,** and staff who read the screen in theirs (14 languages).
- **Fewer remakes, less waste, hands-free hygiene,** and new staff productive on day one.
- **Private and affordable:** no audio is ever stored, records stay on the shop's device, and it runs with no subscription and no API keys.

More, with the comparison against POS and ordering apps: **[docs/PROBLEMS.md](docs/PROBLEMS.md#what-it-fixes-that-we-didnt-set-out-to-fix)**.

## Tested on a real counter recording

Three people ordering over each other in Hinglish: 17 seconds, 5 turns, one change of mind, one "only some of them". From the raw audio, OrderSuno produced:

| Customer | What they said | Slip |
|---|---|---|
| **C1** | "Bhaiya teen samose aur teen chai kar dijiye" … later … "chaar samose kar dijiye" | 4 Samosa, 3 Chai · **₹120** |
| **C2** | "Mere liye do parathe aur do coffee" … later … "meri ek coffee cheeni ke bagair" | 2 Paratha, 2 Coffee *(1 bina cheeni)* · **₹140** |
| **C3** | "Beta mere liye ek fried rice aur ek coke le aana" | 1 Fried rice, 1 Coke · **₹120** |

All three slips were correct with the cloud models and with the local ones:

- **Close turns:** C1 and C2 spoke 0.4 s apart and still got separate slips.
- **Change of mind:** C1's "chaar" updated the existing samosa line.
- **Partial modifier:** C2's "cheeni ke bagair" applied to one coffee, not both.

| Stage, measured on that run | Local (no keys, CPU) | Cloud (Sarvam + Gemini) |
|---|---|---|
| Speech detection, whole 17 s clip | 0.19 s | 0.19 s |
| Who is speaking, per turn | 0.05 – 0.8 s | 0.05 – 0.8 s |
| Speech to text, per turn | 3 – 5 s (Whisper small) | **0.3 – 1.3 s** (Saaras v4) |
| Reading the order, per turn | **under 15 ms** (rules) | 1.4 – 1.9 s (Gemini Flash-Lite) |

One recording is a smoke test, not a benchmark. The 114 automated tests cover the edge cases.

## Run it in one command

```bash
python run.py
```

Needs **Python 3.11+**, plus **Node.js** on the first run to build the web app. `run.py` sets up a Python environment in `server/.venv`, installs the packages, builds the app and opens **http://localhost:8000**. Later runs skip whatever is already done and start in seconds. `python run.py --help` lists the options.

1. **First start:** create the shop's owner account (any username, a password of 8+ characters). A short welcome follows: pick the screen language, a ready-made menu (chai stall, dhaba, South Indian tiffin, or chaat and snacks) and, optionally, the shop's UPI ID. Every step can be skipped and changed later in Setup; the owner can add staff accounts there too.
2. Tap **Mic chalu karo**. A yellow strip asks the operator to record their voice once (10 seconds, under **Setup → Awaaz**), so their own questions never turn into a customer's slip.
3. Start ordering.

**No API keys, no `.env`, no GPU.** Everything runs locally. The speech models (about 600 MB) download on the first start; after that it works offline.

For the cloud models, add your keys (both have free tiers) and restart. There's no switch: with a key set, that part always uses the cloud model.

```bash
cp .env.example .env          # fill in GEMINI_API_KEY and SARVAM_API_KEY
python run.py
```

If a key is missing, that one part stays local. If Gemini is slow (over 4 s) or hits its usage limit, the rule reducer reads the orders for the next minute and the screen says so. **The counter never stops taking orders.**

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
| **C3:** `?` 2 samoosaa | ₹0 | Unclear word flagged and not charged; tap **Samosa?** and it becomes 2 Samosa, ₹30 |

Then tap **Confirm** on a slip: the bill opens with a UPI QR for that exact amount, paying the shop's UPI ID. C3's Confirm stays locked until its `?` is settled. Tap **Paid** and watch it tear off onto the spike. **Hisaab** totals the day, and **Purana hisaab** opens earlier days.

Two more to try: "**Ek paneer tikka aur ek chai**" (the off-menu item keeps its full name, costs ₹0 and blocks the bill until you tap **Hatao**), and "**दो चाय और एक samosa**" (Chai gets an **Anuvaad · चाय** tag).

No second or third person around? Play a recording of a counter from a phone held near the mic; it goes through the same pipeline as live voices.

No mic handy? Type the same lines through the API (`POST /api/simulate/utterance`), or run any recording through the full pipeline with `POST /api/simulate/clip`. See [docs/API.md](docs/API.md).

## How it works

```mermaid
flowchart LR
    A["Counter phone<br/>mic → AudioWorklet<br/>16 kHz PCM, 20 ms frames"] -- WebSocket --> B["Silero VAD<br/>turn ends on a 0.6 s pause"]
    B --> C["Voice-change split<br/>two people, no gap"]
    C --> D{"Voice match<br/>CAM++ embeddings"}
    D -- operator --> E["Operator line<br/>kept as context"]
    D -- "customer<br/>(settled? new slip)" --> F["Speech to text<br/>Saaras v4<br/>(Whisper if it fails)"]
    F --> G["Order reader<br/>Gemini<br/>(rules if slow or limited)"]
    E -.-> G
    G --> H["Pricing and checks<br/>menu prices · ? lines ₹0<br/>translation tag"]
    H -- order.updated --> I["Every screen<br/>slip scribbles, then prints"]
    H --> J[("SQLite<br/>every order, every day")]
    I -- "Confirm<br/>(only with no ? left)" --> K["Bill · UPI QR · Paid"]
```

Three decisions do most of the work:

1. **The reducer always returns the whole order, never a diff.** Each turn sends the customer's current slip plus their new words and gets the full updated slip back. That makes every update idempotent, easy to debug, and immune to "added twice" bugs.
2. **Every model has a local fallback.** Each cloud model is used whenever its key is set. If one fails or runs slow, the local version takes that turn (and, after a timeout or rate limit, the next minute) and the screen says why. No key, bad network, rate limit: orders keep flowing.
3. **Models read speech; code handles money.** The LLM never sees a price. The server checks every item against the menu, computes every total, and flags anything it isn't sure about (confidence below 0.75). A flagged line costs ₹0 and blocks the bill until the operator settles it with one tap.

The full design, with the trade-offs and diagrams: **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**. The problem it solves and why it wins: **[docs/PROBLEMS.md](docs/PROBLEMS.md)**. The live event format: **[docs/contract.md](docs/contract.md)**.

## Cloud models and local fallbacks

There is no mode switch. Each part uses its cloud model when its key is set, and its local version otherwise
or when the cloud model fails.

| | Local (no key, or fallback) | Cloud (key set) |
|---|---|---|
| **Needs** | nothing | a reader for orders: a local Gemma 4 E2B server, or `GEMINI_API_KEY`; optionally `SARVAM_API_KEY` |
| **Speech to text** | Whisper `small`, on the machine | Sarvam **Saaras v4** in `codemix` mode, menu items sent as keyterms (Whisper if no Sarvam key) |
| **Reading the order** | Rule-based reducer, instant | **Gemma 4 E2B** on this machine (`REDUCER_BACKEND=local`) or **Gemini 3.5 Flash-Lite** (`REDUCER_BACKEND=gemini`), output held to a JSON schema |
| **Who is speaking** | Silero VAD + CAM++ voice embeddings, local ONNX | same |

Each part falls back on its own: a missing Sarvam key just keeps Whisper listening. A failed Gemini turn
uses the rules for that turn; after a timeout or rate limit, the rules read every turn for 60 seconds before
Gemini is tried again, so customers don't wait 4 s a turn for a struggling model.

The rule-based reducer is no toy. It has 67 tests of its own, covering:

- mind changes and cancellations ("rehne do", "hatao", "sab cancel")
- weights ("aadha kilo cheeni", "250 gram")
- Bengali numbers ("dui cha aar tin singara")
- Devanagari input ("दो चाय और एक समोसा")
- the *do = two / do = give* trap
- answers to operator questions
- items not on the menu ("do paneer tikka", "2 diet coke", "ek masala dosa")
- spotting a translation ("चाय", "tea") versus a spelling variant ("chay", "samose")

## Reading orders on this machine: Gemma 4 E2B

OrderSuno can read orders with **Gemma 4 E2B** served locally by **vLLM**, first the base model, then a
version fine-tuned on OrderSuno's own data, instead of Gemini. The server sends exactly the same prompt, menu
and message either way.

```bash
BASE_MODEL=mlx-community/gemma-4-e2b-it-8bit scripts/local_llm/serve_vllm.sh base   # Mac: vLLM + Metal, port 8001
# in .env: REDUCER_BACKEND=local  LOCAL_LLM_MODEL=gemma-4-e2b  LOCAL_LLM_TIMEOUT_S=15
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
staff accounts. **Staff** run the counter: slips, bills and hisaab.

- Passwords are hashed with scrypt.
- Sessions are HttpOnly cookies.
- Repeated wrong passwords lock that username for five minutes.

## The counter screen: steel counter, carbon slips

Every dhaba already runs on objects: a yellow carbon-copy pad, a steel rail for tickets, a spike for paid bills. OrderSuno is built out of exactly those objects, so an operator understands it in one look.

- **Scribble to print.** While a customer talks, their words write onto their slip in blue pen. When the order is understood, the scribble shrinks to one "heard" line and the items stamp in, one by one.
- **Bill in one tap.** Confirm opens the bill with a UPI QR for the exact amount. Paid tears the slip off the rail and drops it onto the spike.
- **Fix without typing.** Tap a `?` chip to accept the suggestion or **Hatao** to remove the line, nudge a quantity, or discard a slip. Confirm stays locked while any `?` is left.
- **Anuvaad tag.** An item said in another language or word shows the customer's word under the menu name.
- **Hisaab and Purana hisaab.** Today's sales, order count and best sellers on a ruled khata page; earlier days on their own page (`?view=khata`) with every order, a status filter and a CSV download.
- **14 screen languages** (Setup → Bhasha) and a read-only **kitchen view** (`?view=kitchen`).
- **Truck-art clip colours:** marigold, parrot, rani and peacock, one per customer.
- **Tablet or phone.** On a phone, the rail scrolls sideways and the spike becomes a "done" badge. 17 px minimum text and 48 px touch targets throughout, and reduced motion is respected.
- **Setup, once.** Record the operator's voice, edit the menu and the words customers use for each item, set the shop's UPI ID (with a ₹1 test QR to scan first). All saved on the server.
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
├── web/                     React app: counter screen, slips, bill, past accounts, mic, live socket, login
├── server/
│   ├── app/main.py          REST under /api, live audio on /ws/counter
│   ├── app/auth.py, db.py   staff accounts, logins, SQLite
│   ├── app/counter.py       slips, customers, reader fallback, billing gate
│   ├── app/pipeline/        VAD, voice-change split, speaker matching, audio session
│   ├── app/asr/             Saaras (cloud) and Whisper (local fallback)
│   ├── app/reducer/         Gemini / local Gemma, rules, pricing, translation check, transliteration
│   └── tests/               114 tests: reducer, Gemini and local-model contracts, API flow, voices, logins
├── scripts/
│   ├── data_pipeline/       menus → conversations → checks → train/test set → evaluation
│   ├── finetune/            Unsloth notebook for Colab / Kaggle
│   └── local_llm/           serve Gemma 4 E2B with vLLM, smoke test
└── docs/                    the problem and the case, architecture, API reference, event contract, local model guide
```

## Develop

```bash
# Backend: run.py with --reload restarts the server on every Python change
python run.py --reload
cd server
.venv/bin/python -m pip install -r requirements-dev.txt   # Windows: .venv\Scripts\python
.venv/bin/python -m pytest                                 # 114 tests, no keys or network needed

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
| `GEMINI_API_KEY` | none | Gemini reads every order when set ([free key](https://aistudio.google.com/apikey)) |
| `LLM_TIMEOUT_S` | `4` | Gemini deadline; past it (or on a rate limit) the rules read orders for 60 s |
| `SARVAM_API_KEY` | none | Sarvam speech to text when set (Whisper is the fallback) |
| `REDUCER_BACKEND` | `gemini` | `local` reads orders with Gemma 4 E2B on a vLLM / OpenAI-compatible server |
| `LOCAL_LLM_BASE_URL` | `http://localhost:8001/v1` | Where the local model is served |
| `LOCAL_LLM_MODEL` | `gemma-4-e2b` | `ordersuno-e2b` for the fine-tuned adapter |
| `LOCAL_LLM_TIMEOUT_S` | `8` | Local model deadline before the rules take over (15 on a laptop) |
| `OWNER_USERNAME` / `OWNER_PASSWORD` | none | Create the owner account on first start (otherwise from the login screen) |
| `WHISPER_MODEL` | `small` | Local speech model: `tiny`, `base`, `small` or `medium` |
| `UPI_VPA` | none | Starting UPI ID for the bill's QR. Usually set in **Setup → UPI** instead; with none, the bill shows a demo QR that can't move money. |
| `SHOP_NAME` | `OrderSuno` | Starting shop name for the bill and the customer's UPI app (also in Setup) |

Tuning knobs for the audio pipeline are listed in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md#configuration).

## What's next

- **Streaming transcription,** so the handwriting appears mid-sentence.
- **No slip for chit-chat:** create a customer only once they actually name an item.
- **Tune the voice thresholds** from `speakers.log` and recordings of 3–6 people ordering.
- **Move a line between customers, merge two slips:** the backend has both; the screens come next.
- **A labelled field-test set** of real Saaras transcripts, to score Gemini, base Gemma and the fine-tune on
  real speech (`scripts/data_pipeline/05_eval_reducer.py --real`).
- **Fine-tuned Gemma 4 E2B on a GPU server,** so the counter needs no cloud model at all.
- **Thermal printer.**

Where each edge stands today, and what already covers it: [docs/PROBLEMS.md](docs/PROBLEMS.md#where-it-is-today-and-where-it-goes-next).

## Team

Built at the **Scalar × Wispr Flow hackathon**, with code and prompts dictated through Wispr Flow.

| | |
|---|---|
| **Abdul Muizz** | Backend: audio pipeline, speaker detection, transcription, order reducer, pricing |
| **Babar** | Frontend: counter screen, motion design, mic capture, bill and UPI, phone layout |

## License

[MIT](LICENSE)
