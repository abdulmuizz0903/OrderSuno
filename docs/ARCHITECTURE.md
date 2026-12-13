# OrderSuno architecture

How a spoken order becomes a priced slip, and why it is built this way. For the event format see [contract.md](contract.md); for endpoints see [API.md](API.md); for the problem it solves and why it is built for a real counter, see [PROBLEMS.md](PROBLEMS.md).

## The shape of the system

```mermaid
flowchart TB
    subgraph Browser["Browser (web/), served by the same server"]
        MIC["AudioWorklet<br/>48 kHz → 16 kHz PCM16, 20 ms frames"]
        STORE["Zustand store<br/>applyEvent(): one door for every event"]
        UI["Counter screen<br/>rail · slips · bill · spike"]
        KHATA["Purana hisaab page<br/>?view=khata"]
    end
    subgraph Server["Server (server/app/), one process on port 8000"]
        WS["/ws/counter"]
        SESSION["AudioSession<br/>VAD · voice split · speaker match"]
        COUNTER["Counter<br/>orders · customers · operator lines<br/>reader fallback · billing gate"]
        REST["/api/*"]
        DB[("SQLite ordersuno.db<br/>orders · ledger · menu · accounts")]
        LOG[["speakers.log<br/>match scores, no audio"]]
    end
    subgraph Cloud["Cloud, when its key is set"]
        SARVAM["Sarvam Saaras v4"]
        GEMINI["Gemini"]
    end
    MIC -- binary frames --> WS --> SESSION --> COUNTER
    SESSION --> LOG
    COUNTER -- JSON events --> WS --> STORE --> UI
    UI -- confirm · paid · edit --> REST --> COUNTER
    KHATA -- days · history · hisaab --> REST
    COUNTER --> DB
    REST --> DB
    COUNTER <-.-> SARVAM
    COUNTER <-.-> GEMINI
```

- **Audio goes in on one socket; JSON events come out on the same socket.** Every connected screen gets every event, so a second phone or a kitchen display stays in step for free.
- **REST is only for operator actions** (confirm, paid, edits, menu). Their results also go out as `order.updated` events, so the event stream is the single source of truth for the screen.
- **A newly connected socket is replayed the current state first,** so a reload or a dropped network never loses a slip.

## The life of one turn

| Step | Code | What happens | Measured |
|---|---|---|---|
| 1. Detect speech | [pipeline/vad.py](../server/app/pipeline/vad.py) | Silero VAD (ONNX). A turn closes after a 0.6 s pause or 8 s of speech. The same pass measures the noise floor. | 0.19 s for 17 s of audio |
| 2. Split by voice | [pipeline/speakers.py](../server/app/pipeline/speakers.py) `split_by_speaker` | If two people spoke with no pause between them, cut the turn where the voice changes. | 50–450 ms per turn |
| 3. Who spoke | [pipeline/speakers.py](../server/app/pipeline/speakers.py) `SpeakerRouter` | A CAM++ voice embedding is matched to the operator or a known customer, or starts a new customer. | 25–45 ms per embedding |
| 4. Speech to text | [asr/](../server/app/asr/) | Saaras v4 when `SARVAM_API_KEY` is set, else (or when Sarvam fails) Whisper small, with menu names as hints. | 0.3–1.3 s or 3–5 s |
| 5. Read the order | [reducer/](../server/app/reducer/) | Gemini (or a local Gemma 4 E2B) turns current slip + new words into the full updated slip; the rule reducer takes over when it is slow, limited or failing. | 1.4–1.9 s or under 15 ms |
| 6. Price and check | [reducer/pricing.py](../server/app/reducer/pricing.py) | Menu prices, modifier surcharges, review flags, translation marks. | under 1 ms |
| 7. Broadcast | [counter.py](../server/app/counter.py) | `transcript.partial`, then `order.updated`, then `latency`. | |

Each turn is processed in order of arrival for speaker matching. Transcription and reading then run **in parallel across customers but in order within one customer**: each voice has its own FIFO lock. Two people ordering at once don't wait for each other, and one person's "teen chai" can never overtake their own earlier "do chai".

## Telling customers apart

The hard case at a counter isn't overlap; it's **turn-taking with no gap**. In our field recording, the second customer started 0.4 s after the first stopped, shorter than any sensible pause threshold, so the VAD hands over one segment containing two voices.

`split_by_speaker` fixes this in three steps:

1. **Embed sliding windows.** Take 1.5 s windows, 0.5 s apart.
2. **Find the strongest change.** For every candidate boundary, compare the average voice on the left with the average on the right, and keep the boundary where they differ most.
3. **Cut only on a clear change.** If the two sides' similarity is below **0.45**, cut. The cut snaps to the quietest 20 ms nearby, usually the breath between speakers. It recurses once, so three voices in one segment also separate.

The 0.45 threshold comes from the field recording. Single-speaker turns never dropped below 0.62 between halves, while the two-speaker turn dropped to 0.20.

Matching after that is online clustering:

- **Joining a customer:** a turn joins the closest customer if their cosine similarity is at least 0.30 (0.40 for a customer quiet for over two minutes, so a slip left open doesn't grab a newcomer) **and** that customer is clearly the closest, at least 0.10 ahead of the next. Nearly tied starts a new voice: a slip to merge is safer than a mixed one. Only a solid match (0.6 or more) updates that customer's average voice; a weak one joins without blending in, so one wrong join can't turn a print into a mix of two people.
- **Operator first:** the operator's enrolled voice is checked before customers, at 0.55, and never makes a slip.
- **Short turns:** turns under 0.9 s ("haan") give unreliable embeddings, so they join the closest known voice instead of creating a new customer, but only if it is at least 0.3 similar.
- **Every decision is logged** to `DATA_DIR/speakers.log` with its scores (best, second best, operator) and what was said: numbers and text only, never audio. That is what the thresholds are tuned from.
- **No ghost slips:** a voice that never says anything orderable (a cough, a passer-by's "hmm") is forgotten, so it never becomes a slip.

**How 0.30 was chosen.** A three-customer counter recording was replayed through the real pipeline in 16 damaged versions (phone-speaker band, noise at 15 and 8 dB, room echo, quiet, a speaker played into a mic, turns cut short). Clean, the same person scored 0.70–0.80 and different people at most 0.23; through a speaker into a mic, the same person fell to 0.34 while different people rose to 0.43, because the channel colours every voice alike. Live, through a real speaker and mic, the same customer's two sentences scored 0.33 and the old 0.50 bar gave them two slips. With 0.30 and the 0.10 margin the real router made no wrong decision in any version; 0.50 made three. `scripts/voices.py` prints the similarity matrix for any new recording.

The 0.6 rule for blending, the 0.3 floor for short turns and the log were added after voices mixed on a real counter: [PROBLEMS.md, Built on a real counter](PROBLEMS.md#built-on-a-real-counter).

### A voice, from first words to settled

```mermaid
stateDiagram-v2
    [*] --> New: a turn matches no one
    New --> Dropped: only a cough, "hmm" or nothing
    New --> Customer: first useful words, gets C1, C2…
    Customer --> Customer: more turns join (0.30 and clearly closest; 0.40 after 2 min quiet)
    Customer --> Settled: slip confirmed, paid, discarded or merged away
    Settled --> Customer: speaks again, NEW number and fresh slip
    Settled --> Forgotten: more than 12 settled prints
    Dropped --> [*]
    Forgotten --> [*]
```

- **Settled, not deleted.** When a slip is settled the voice print is unhooked from that customer, not deleted. It still competes in matching, so the router keeps telling that person apart from everyone else, but if they speak again they get a **new** customer number and a fresh slip; nothing is ever added to a settled bill. Deleting prints instead made every round start from one-turn prints, too weak to separate two people: [PROBLEMS.md, Built on a real counter](PROBLEMS.md#built-on-a-real-counter).
- **Only in memory.** Voice prints are embeddings, never audio, and live only in memory. A restart or `POST /api/reset` clears them; the 12 most recently settled are kept.

**Why not diart or pyannote?** They need torch (several GB) and a Hugging Face token with gated model terms accepted, which a fresh checkout won't have. The ONNX stack is the same family of models (Silero VAD plus a VoxCeleb-trained speaker embedding), needs no token, adds about 30 MB, and was correct on the field recording.

## Reading the order

### The contract every reducer follows

Input: the customer's current lines, their new utterance, and the last 3 operator lines with how long ago each was said. Output: **the full updated line list.**

Returning the whole order instead of a diff is the most important decision in the backend:

- **Idempotent:** replaying a turn gives the same slip.
- **Inspectable:** every turn's output is a complete, readable slip.
- **No "add or update?" ambiguity:** the class of bug where a change of mind adds a second line simply can't happen.

### Rule-based reducer (the fallback)

[reducer/rules.py](../server/app/reducer/rules.py), with [reducer/text.py](../server/app/reducer/text.py) doing the normalising. It reads every turn when no model is set up, and takes over from Gemini when Gemini is slow, limited or failing. It is instant and has 67 tests of its own.

1. **Transliterate.** Devanagari and Bengali become rough Roman text. Bengali maps through its Devanagari twin, because the two Unicode blocks share a layout.
2. **Sound keys.** One spelling per sound (`ee→i`, `oo→u`, `c→k`, `sh→s`, doubled letters collapse, final `y→i`). After this, *cheeni / chini / चीनी* all compare equal, and so do *koffi / coffee / kofi*. The menu aliases get the same treatment.
3. **Clauses.** Split on `,`, `aur`, `and`, `phir`. A clause made only of a number joins the next one as "more" (*ek aur chai*).
4. **Match, longest first.** Modifiers are matched first, so *cheeni kam* is never read as the item *cheeni* (sugar). Then exact aliases, then fuzzy matches with plural stripping.
5. **Quantities.** The number before an item, looking past unit and modifier words (*aadha kilo cheeni*, *do kadak chai*). If there's none before, a number after the item counts, except "do" and "de", because *chai do* means "give me tea".
6. **Apply the rules:**
   - The latest quantity wins.
   - *ek aur* / *one more* adds instead.
   - A smaller number plus a modifier means "only some of them" and becomes a per-unit modifier.
   - Cancel phrases remove the item they mention, or the last one touched if none is named.
   - *haan* after an operator question edits the item asked about.
7. **The customer's own words are kept.** `heard_as` keeps each word as it was said, in its own script ("चाय", not "chaay"), so the slip shows what was really said and a translation can be spotted.
8. **Unknown words.** A word after a number (looking past modifiers: "ek masala dosa") that matches nothing becomes a flagged line, keeping its whole name: "do paneer tikka" is 2 × "paneer tikka", not 2 × "paneer". An unknown word right before a menu item makes one flagged line with that item as the suggestion: "2 diet coke" is 2 × "diet coke", suggestion Coke. A close sound-alike becomes the suggestion. It is never silently dropped and never guessed.

### Gemini reducer (the default)

[reducer/llm.py](../server/app/reducer/llm.py). Used for every turn whenever `GEMINI_API_KEY` is set; there is no on/off switch. `REDUCER_BACKEND=local` points the same prompt at a local Gemma 4 E2B instead ([LOCAL_LLM.md](LOCAL_LLM.md)).

- **Output held to a schema.** Gemini's `response_schema` is a Pydantic model, so the output is always valid JSON in the right shape.
- **Stable prompt.** The menu and rules sit in the system instruction, which stays the same from turn to turn; only the slip and the new words change.
- **Thinking set to minimal.** If a model rejects that, the call retries once with the model's default and remembers the choice.
- **The server distrusts the answer:**
  - Menu ids are checked against the menu. An id we don't sell becomes a flagged line at confidence 0.5 or lower.
  - A suggestion is kept only if it *sounds like* what was heard, with similarity of at least 0.6 between sound keys. This rule exists because a run once suggested Chai for "silver", which would have priced 18 of them.
  - Line ids are kept stable across turns, so the UI highlights exactly the changed lines.
- **Any language in, menu item out.** Customers can order in any of 13 languages; Gemini maps the word to the menu item and keeps their word in `heard_as`.
- **Fallback, with a rest.** Any error or refusal falls back to the rule reducer for that turn. A timeout (4 s, `LLM_TIMEOUT_S`) or a rate limit (HTTP 429, quota) also starts a **60-second rest**: the rules read every turn until it ends, so customers don't each wait 4 s for a model that is struggling. Each fallback sends an `error` event explaining why.

```mermaid
flowchart LR
    T["Customer's words"] --> K{"Gemini key set<br/>and not resting?"}
    K -- no --> R["Rule reducer<br/>instant"]
    K -- yes --> G["Gemini<br/>4 s deadline"]
    G -- answer --> P["Pricing and checks"]
    G -- "timeout or 429" --> REST["Rest 60 s<br/>error event"] --> R
    G -- "other error" --> E["error event"] --> R
    R --> P
```

### Spotting a translation

When a line matches a menu item, [reducer/pricing.py](../server/app/reducer/pricing.py) `is_translation` compares the customer's word with the menu name. Any letter in another script means another language ("காபி", "चाय" for Coffee and Chai). In the same script, it's a translation unless some word sounds like a word of the menu name ("tea" for Chai is; "chay", "samose", "cutting chai", "vadapav" are not). The line gets `translated: true`, and the slip shows **Anuvaad · their word** under the menu name. The bill prints the menu name only.

## Money

[reducer/pricing.py](../server/app/reducer/pricing.py) is the only code that produces a rupee figure.

- **Line total:** `price × quantity + modifier surcharges × quantity + per-unit surcharges × count`.
- **Weights are converted to the item's unit:** 250 gram of a per-kg item is 0.25.
- **A line not matched to the menu costs ₹0**, with or without a suggestion, until the operator settles it: accept the suggestion, pick the item, or remove it. Charging the guess once put "pasta ₹40" on a bill, priced as the Paratha it only sounded like.
- **No bill while a line is a `?`:** confirm and paid return 409 naming the lines to check first, and the slip's Confirm button waits for them.

```mermaid
flowchart LR
    L["A line on the slip"] --> M{"Matched to the menu<br/>and confidence ≥ 0.75?"}
    M -- yes --> OK["Priced from the menu"]
    M -- no --> Q["Red ? · ₹0<br/>Confirm locked"]
    Q -- "tap Samosa? or pick the item" --> OK
    Q -- "tap Hatao" --> GONE["Line removed"]
    OK --> C{"Every line settled?"}
    GONE --> C
    C -- yes --> B["Confirm → bill and UPI QR → Paid"]
```

The ₹0 rule and the gate came from a real bill: [PROBLEMS.md, Built on a real counter](PROBLEMS.md#built-on-a-real-counter).
- **Review flag:** anything below 0.75 confidence, or not on the menu, gets `needs_review: true`.

## Failure is designed for

| Failure | What happens |
|---|---|
| No keys at all | Everything runs locally (Whisper, rules). The app starts and works. |
| One key missing | `GET /api/settings` names the key; that part runs locally. |
| Sarvam error or timeout (10 s) | The turn is re-transcribed with local Whisper; the screen shows an `error` event. |
| Gemini error or refusal | That turn uses the rule reducer; the screen shows an `error` event. |
| Gemini timeout (4 s) or rate limit (429) | The rule reducer reads every turn for 60 s, then Gemini is tried again; one `error` event says so. |
| Bulbul unavailable (`/api/tts`) | Answers 503 with `fallback: browser`, so a client can speak the text itself. |
| Socket drops | The browser reconnects with backoff (0.5 s to 5 s); the server replays the current slips. |
| Local models missing | They download on first start (`run.py`); after that the app works offline. |
| Customer walks away | `order.stale` after 120 s untouched; the operator keeps or discards the slip. |
| An item not on the menu | Flagged `?`, ₹0, and confirm/paid refuse until the operator settles it. |
| Constant background noise | `noise.high` after 10 s of loud non-speech; `noise.ok` after 1.5 s of quiet. |

## State and storage

- **Live counter state is in memory:** slips being spoken, customers, voices and operator lines. `POST /api/reset` clears it for a fresh start; saved orders stay.
- **A settled customer who speaks again is a new customer.** See [A voice, from first words to settled](#a-voice-from-first-words-to-settled). Audio is never stored.
- **`DATA_DIR/speakers.log`** records every "who spoke" decision with its scores and what was said (up to about 3 MB, rotated), for tuning the voice thresholds.
- **Everything else is in one SQLite database, `DATA_DIR/ordersuno.db`** ([db.py](../server/app/db.py)):

| Table | Holds |
|---|---|
| `orders` | Every order in every state, saved on each change, with when it was confirmed, paid or discarded. Feeds the hisaab, `GET /api/orders/history`, `GET /api/hisaab/days` and the Purana hisaab page. A reset never clears it; only `clear_hisaab=true` does, and that empties every day. |
| `order_events` | The ledger: each status change, its total, and which account did it. |
| `menu_items` | The menu, edited in Setup → Menu. |
| `settings` | The shop's UPI ID and name. |
| `operator` | The operator's voice print, recorded in Setup → Awaaz. |
| `users`, `sessions` | Owner and staff accounts (scrypt-hashed passwords) and logins (only a SHA-256 of each token). See [auth.py](../server/app/auth.py). |

  On first start, older loose files (`menu.json`, `shop.json`, `settings.json`, `operator_voice.npy`, `hisaab.db`) are copied in once and then left alone.
- **Accounts:** the first account is the owner, made on the login screen or from `OWNER_USERNAME` / `OWNER_PASSWORD`. The owner sets the shop up and adds staff; staff run the counter.
- **Replays:** every broadcast event is recorded with its time offset. `POST /api/replays` saves the run as `[{at, event}]`, the same shape as the frontend's mock script, so a good run can be replayed on stage if the network fails.

## Configuration

Every setting is optional and read from the environment ([config.py](../server/app/config.py)).

| Variable | Default | Purpose |
|---|---|---|
| `SARVAM_API_KEY` | none | Saaras v4 transcription (and Bulbul voice for `/api/tts`) |
| `GEMINI_API_KEY` | none | Gemini reducer |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Any model your key lists |
| `OWNER_USERNAME` / `OWNER_PASSWORD` | none | The first owner account, if the shop has none yet |
| `WHISPER_MODEL` | `small` | `tiny` and `base` are faster, `medium` is more accurate |
| `WHISPER_LANGUAGE` | `en` | `en` gives Roman-script Hinglish, which the rules read best |
| `TURN_PAUSE_S` / `TURN_MAX_S` | `0.6` / `8` | When a turn ends |
| `SPEAKER_THRESHOLD` / `OPERATOR_THRESHOLD` | `0.30` / `0.55` | Voice matching (see "How 0.30 was chosen") |
| `REVIEW_CONFIDENCE` | `0.75` | Below this, a line gets the `?` flag |
| `STALE_AFTER_S` | `120` | When to ask "Customer chala gaya?" |
| `LLM_TIMEOUT_S` | `4` | Gemini deadline before the rules take over |
| `REDUCER_BACKEND` | `gemini` | `local` reads orders with Gemma 4 E2B on a vLLM / OpenAI-compatible server ([LOCAL_LLM.md](LOCAL_LLM.md)) |
| `LOCAL_LLM_BASE_URL` / `LOCAL_LLM_MODEL` | `http://localhost:8001/v1` / `gemma-4-e2b` | Where the local model is served, and which one (`ordersuno-e2b` for the fine-tune) |
| `LOCAL_LLM_TIMEOUT_S` | `8` | Local model deadline before the rules take over |
| `UPI_VPA` / `SHOP_NAME` | none / `OrderSuno` | Starting bill details; Setup → UPI overrides them |

Placeholder values copied from `.env.example` (starting with `your-`) count as not set.

## Known limits

- **True simultaneous speech** (two voices on the same syllable) stays in one turn and goes to the stronger voice. Turn-taking with no pause is handled; real overlap would need a separation model. The fix today is the operator's: move a line or merge two slips, which the backend already supports.
- **Local transcription is slow on CPU** (3–5 s per turn with Whisper small). With a Sarvam key it is only the fallback; `WHISPER_MODEL=base` trades accuracy for speed.
- **The voice thresholds come from one recording.** `speakers.log` is there to tune them from real sessions.
- Each edge, what already covers it, and what's next: [PROBLEMS.md](PROBLEMS.md#where-it-is-today-and-where-it-goes-next).
- **One counter per server.** All sockets share one set of slips, which is right for a stall. A second open tab with its mic on will also be heard.
- **Accuracy is measured on one field recording.** A larger labelled set of counter recordings is the next step for a real edit-rate number.
