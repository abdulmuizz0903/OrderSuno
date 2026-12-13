# Problems OrderSuno solves

Every problem we set out to solve, every problem we ran into along the way, and what is still open. For each one: what goes wrong, why, how OrderSuno handles it, and where the code is. The design behind it all is in [ARCHITECTURE.md](ARCHITECTURE.md).

- [Part 1: the problems a busy counter has](#part-1-the-problems-a-busy-counter-has) (what the product is for)
- [Part 2: problems we found while testing](#part-2-problems-we-found-while-testing) (bugs and side effects, fixed)
- [Part 3: still open](#part-3-still-open)

---

## Part 1: the problems a busy counter has

### 1. The order system is one person's memory

**What goes wrong.** At 1 pm, three people order at once. The person behind the counter keeps it all in their head: orders get lost, quantities drift, the customer who changed their mind gets the old order, and the evening hisaab never adds up. A POS screen doesn't help, because nobody has a free hand to type.

**How it's solved.** A phone on the counter listens. Every customer gets **one live slip** that writes itself as they speak. The operator's job shrinks to: glance, tap **Confirm**, show the UPI QR, tap **Paid**.

**Where.** The whole pipeline: [pipeline/session.py](../server/app/pipeline/session.py) → [counter.py](../server/app/counter.py) → the rail in [web/src/components/Rail.tsx](../web/src/components/Rail.tsx).

### 2. Two people order with no pause between them

**What goes wrong.** The hard case isn't true overlap, it's turn-taking with no gap. In our field recording the second customer started 0.4 s after the first stopped, shorter than any sensible pause, so speech detection hands over one stretch of audio with two voices in it.

**How it's solved.** `split_by_speaker` embeds 1.5 s windows, finds the point where the voice changes most, and cuts there if the two sides are clearly different people (similarity below 0.45), snapping to the quietest moment, usually the breath between them.

**Where.** [pipeline/speakers.py](../server/app/pipeline/speakers.py) `split_by_speaker`. Details in [ARCHITECTURE.md](ARCHITECTURE.md#telling-customers-apart).

### 3. Whose words are these: which customer, or the operator?

**What goes wrong.** Words have to land on the right slip, and the operator's own questions ("Maggi spicy chalega?") must never become a customer's order.

**How it's solved.** Each turn gets a CAM++ voice embedding, matched against the operator's enrolled voice first (Setup → Awaaz), then against each customer's voice print. The operator's lines are kept as context for the order reader instead.

**Where.** [pipeline/speakers.py](../server/app/pipeline/speakers.py) `SpeakerRouter`. The rules were tightened after testing: see [problem B](#b-two-peoples-orders-mixed-on-one-slip).

### 4. People don't order the way a form expects

**What goes wrong.** Real orders are Hinglish, in Devanagari or Bengali script, with Bengali numbers, changes of mind, and "only some of them". And the *do* trap: *do chai* is two teas, *chai do* is "give me tea".

**How it's solved.** The reducer always returns the customer's **whole updated order**, never a diff, so a change of mind ("nahi nahi, teen chai kar do") replaces the quantity and can never add a duplicate line. "Teen chai, ek mein cheeni kam" becomes `3 Chai (1 cheeni kam)`. After the operator asks "Maggi spicy chalega?", "haan, par kam spicy" lands on that Maggi.

**Where.** [reducer/llm.py](../server/app/reducer/llm.py) (Gemini) and [reducer/rules.py](../server/app/reducer/rules.py) (the fallback), both tested against the same cases.

### 5. A customer orders in their own language

**What goes wrong.** A customer says "இரண்டு காபி" or "दो चाय" or "ek tea", but the menu says *Coffee* and *Chai*. The order should still be right, and the operator should be able to see that a translation happened, so they can check it.

**How it's solved.** Gemini matches any language to the menu item and keeps the customer's own word. The server marks the line `translated` when the word is in another script or is a different word altogether ("tea" for Chai), and the slip shows a small blue **Anuvaad · காபி** tag under the menu name. Spelling variants ("chay", "samose", "vadapav") are not translations and get no tag. The bill prints only the menu name. The rule reducer (fallback) knows only the words listed for each item in Setup → Menu, so add the local names there.

**Where.** `is_translation` in [reducer/pricing.py](../server/app/reducer/pricing.py); the tag in [web/src/components/Slip.tsx](../web/src/components/Slip.tsx).

### 6. An AI model must never decide what something costs

**What goes wrong.** A language model can misread a number, invent an item, or do arithmetic wrong. On a bill that is money.

**How it's solved.** The model never sees a price. It only says which menu item and how many. The server checks every item against the menu, and [reducer/pricing.py](../server/app/reducer/pricing.py) is the only code that produces a rupee figure. A suggestion from the model is kept only if it *sounds like* what was heard (a run once suggested Chai for "silver").

### 7. Unclear words and things that aren't on the menu

**What goes wrong.** A mumbled word or an item the shop doesn't sell must never be guessed onto a bill.

**How it's solved.** The line gets a red **?** and a one-tap fix: **Samosa?** to accept a suggestion, or **Hatao** (remove). Until it's settled the line costs ₹0, and the slip's **Confirm** stays locked ("Pehle laal ? wale item theek karo"); the server refuses confirm and paid too. This was tightened after testing: see [problem C](#c-off-menu-items-printed-wrong-on-the-bill).

### 8. The cloud is slow, over its limit, or offline

**What goes wrong.** A counter can't stop taking orders because a network call is slow.

**How it's solved.** Every cloud part has a local fallback that takes over on its own:

| Part | Cloud (key set) | Fallback |
|---|---|---|
| Speech to text | Sarvam Saaras v4 | Whisper on the machine, when Sarvam errors or takes over 10 s |
| Reading the order | Gemini | The rule reducer, when Gemini errors, takes over 4 s or is rate limited. After a timeout or a limit it rests for 60 s ([problem E](#e-every-order-waited-for-a-struggling-gemini)). |
| Read-back voice | Sarvam Bulbul | The browser's own voice |

Each fallback shows an `error` event on screen in plain words.

### 9. Noise, and customers who walk away

**What goes wrong.** A loud road drowns out speech; a customer leaves without ordering and their slip hangs on the rail forever.

**How it's solved.** `noise.high` warns after 10 s of loud non-speech. A slip untouched for 120 s asks "Customer chala gaya?" with **Keep** and **Discard**. A voice that only coughs or says "hmm" never becomes a slip.

### 10. Billing, records and accounts

**What goes wrong.** The shop needs to get paid, know what it sold, and know who did what.

**How it's solved.**

- **UPI bill:** Confirm opens a bill with a QR for the exact amount, paying the shop's UPI ID.
- **Every order is saved** in SQLite the moment it changes, with who confirmed, billed or discarded it. A server restart or a counter reset loses nothing.
- **Hisaab** shows today's sales, and **Purana hisaab** (past accounts, `?view=khata`) shows any earlier day: totals, what sold, every order with its time, status and who handled it, a status filter, and a CSV download for Excel. See [problem F](#f-no-way-to-see-yesterdays-accounts).
- **Staff logins:** the owner sets up the shop; staff run the counter. Passwords are scrypt-hashed.

### 11. Different people, different screens

**What goes wrong.** The operator might read Tamil, the kitchen needs big type and no buttons, and the shop might have a phone, not a tablet.

**How it's solved.** The screen is in **14 languages** (Hinglish, English and 12 Indian languages, Setup → Bhasha), each phone keeping its own choice. `?view=kitchen` is a read-only kitchen display. The layout works from a 320 px phone to a tablet.

---

## Part 2: problems we found while testing

These came up on a real counter in December 2026. Each one is fixed and covered by tests.

### A. A returning customer's words landed on their finished slip

**What happened.** A customer whose order was already confirmed and paid spoke again, and their new words went onto the old, finished slip.

**First fix, and the problem it caused.** We deleted a customer's voice print once their slip was confirmed, paid, discarded or merged. That fixed the old slip, but broke telling people apart: every round now started from voice prints built from a single short sentence, which are too weak to separate two people. With two voices, one person's order went missing or the two were mixed onto one slip (seen at C8–C10).

**How it's solved now.** The voice print is **unhooked** from the customer instead of deleted. It stays (in memory only, the 12 most recent) so the router still knows "this is A, not B", but it points to no customer, so A's next words start a **fresh slip under a new number**. Nothing is ever added to a settled bill.

**Where.** `SpeakerRouter.retire_customer` in [pipeline/speakers.py](../server/app/pipeline/speakers.py), called from `Counter._forget_voice` in [counter.py](../server/app/counter.py). See the [voice lifecycle diagram](ARCHITECTURE.md#a-voice-from-first-words-to-settled).

### B. Two people's orders mixed on one slip

**What happened.** With several people ordering, one slip collected turns from different people (C7 got five turns from different voices in 24 s), and slips left open for 14 minutes picked up new customers.

**Why.** Three rules were too loose:

1. **Every match reshaped the voice print,** even a weak one. One wrong join blended two people into one print, which then attracted both.
2. **An open slip's voice never aged.** A customer silent for minutes still collected anyone who sounded a bit like them.
3. **A short turn** (under 0.9 s, like "2200" or "haan") **always joined the closest voice,** however different it sounded.

**How it's solved.**

1. Only a solid match (similarity 0.6 or more) updates a voice print; a weaker one (0.5–0.6) joins without changing it.
2. A customer quiet for over 2 minutes needs 0.6, not 0.5, to collect new words.
3. A short turn joins only a voice at least 0.3 similar; otherwise it's someone new (and dropped if it said nothing useful).
4. **Every decision is logged** to `server/data/speakers.log`: the similarity scores, which slip it chose and why, and what was said. Numbers and text only, never audio. This is what the thresholds get tuned from.

**What helps most on site.** Record the operator's voice in Setup → Awaaz. Without it, everything the operator says is treated as a customer and can blend with real customers' voices.

**Where.** `SpeakerRouter.assign` in [pipeline/speakers.py](../server/app/pipeline/speakers.py).

### C. Off-menu items printed wrong on the bill

**What happened.** Speech recognition heard the words correctly, but the bill was wrong:

| Customer said | Bill showed | Why |
|---|---|---|
| "ek pasta aur ek samosa" | pasta **₹40** | Charged at Paratha's price, the item it loosely sounded like |
| "2 diet coke" | 2 × diet ₹0 **+ 1 Coke ₹40** | Split in two; the quantity landed on the wrong half |
| "do paneer tikka" | 2 × paneer | Only the first word of an unknown name was kept |
| "ek masala dosa" | nothing | "masala" is a chai modifier, so "dosa" didn't count as following a number |
| any of the above | printed as normal lines | The bill hid the `?`, and confirming wasn't blocked |

**How it's solved.**

1. **Whole names:** an off-menu item keeps its full name, up to three words ("paneer tikka", "masala dosa", "bun maska"), with the right quantity. An unknown word right before a menu item makes one flagged line with that item as the suggestion: 2 × "diet coke", suggestion **Coke?**. Words like *nahi*, *cancel*, *dena*, *bhaiya* never become part of a name.
2. **No charge for a guess:** a line not matched to the menu costs ₹0 until the operator accepts the suggestion, picks the item, or removes it. This applies to Gemini's suggestions too.
3. **No bill until every `?` is settled:** Confirm is locked on the slip, the server answers 409 ("Check these first: paneer tikka"), and a doubtful line on a bill would be printed in red with a `?`.

**Where.** `_whole_names` in [reducer/rules.py](../server/app/reducer/rules.py), [reducer/pricing.py](../server/app/reducer/pricing.py), `_check_nothing_doubtful` in [counter.py](../server/app/counter.py), `FlagChip` in [Slip.tsx](../web/src/components/Slip.tsx).

### D. The customer's word lost its script

**What happened.** The rule reducer saved "चाय" as "chaay" (its Roman sound key), so the slip couldn't show what was really said, and a translation couldn't be spotted.

**How it's solved.** The reducer now keeps each word as the customer said it, in their own script. Off-menu names stay readable too ("पनीर टिक्का").

**Where.** `reduce_rules` and `_Matcher._heard` in [reducer/rules.py](../server/app/reducer/rules.py).

### E. Every order waited for a struggling Gemini

**What happened.** There was a Smart on/off switch in the top bar and Setup. With it on, a slow Gemini made every single turn wait the full 4 s timeout before falling back. With it off, Gemini was never used.

**How it's solved.** The switch is gone: Gemini reads every order whenever `GEMINI_API_KEY` is set (Sarvam likewise with its key). The rule reducer is only the fallback, and after a timeout or a rate limit (HTTP 429, "quota") it reads every turn for **60 seconds** before Gemini is tried again, so customers don't wait on a model that's struggling. A one-off error (a broken reply, say) falls back for that turn only. `PUT /api/settings` and `SMART_MODE` are removed.

**Where.** `Counter.apply_utterance` and `_llm_failed` in [counter.py](../server/app/counter.py); [config.py](../server/app/config.py).

### F. No way to see yesterday's accounts

**What happened.** Every order was already saved permanently, but the screen only ever showed today, so it looked as if a reset or a new day wiped the records.

**How it's solved.** A **Purana hisaab** page (Hisaab → Purana hisaab, or `?view=khata`): a list of every day with its sales and how many were paid or cancelled, arrows and a date picker, the day's totals and items sold, every order with time, customer, items, amount, status and who handled it, a status filter, and a CSV download that opens correctly in Excel (Hindi included). The date is in the address, so a day can be bookmarked.

**Where.** [web/src/pages/KhataPage.tsx](../web/src/pages/KhataPage.tsx); `GET /api/hisaab/days` in [main.py](../server/app/main.py) and `OrdersDb.days` in [db.py](../server/app/db.py).

### G. Setting up needed Docker and two processes

**What happened.** Running the app meant Docker Compose with separate server and web containers behind nginx.

**How it's solved.** `python run.py` sets up the Python environment, builds the web app, and starts **one process on one port** (8000) that serves the app, the API and the live audio. Docker is gone.

**Where.** [run.py](../run.py); the static file serving at the end of [main.py](../server/app/main.py).

---

## Part 3: still open

Known and not fixed yet, roughly in order of how much they matter at a counter.

| Problem | What happens | Plan |
|---|---|---|
| **Chit-chat makes an invisible empty slip** | A full sentence that isn't an order ("messing around with it") creates a customer and an empty live slip. The rail hides empty slips, so it can't be discarded; it uses up a customer number (the rail goes C4, C6…) and keeps that voice attached. | Don't create a customer until a turn actually contains an item: run the reducer on an empty order first, and keep the voice print unattached if it finds nothing. |
| **Voice thresholds are educated guesses** | 0.5 to join, 0.45 to split two voices in one breath, 0.6 for solid matches. They came from one field recording. | Tune them from `speakers.log` after a session with 2–3 people, and measure with recordings of 3–6 people ordering. |
| **True overlap** | Two voices on the same syllable stay in one turn and go to the stronger voice. | Needs a speech separation model. Today the operator moves a line or merges two slips. |
| **Garbled Kannada names** | One Kannada order produced "ವರ್ಲಿ" for idli and a name mixing Kannada and Bengali letters. This is speech recognition or Gemini, not voice matching. | Collect examples and check Sarvam's output against Gemini's. |
| **`POST /api/reset?clear_hisaab=true` deletes every day** | It empties the whole order record, not just today's. Nothing in the app calls it. | Limit it to one day, or remove it. |
| **Whisper loads at start even with a Sarvam key** | About 3 s and a few hundred MB, so it's ready the moment Sarvam fails. | Optionally load it on the first Sarvam failure instead. |
| **Move a line or merge slips from the screen** | The server supports both; the slip screen doesn't offer them yet. | Add them to Edit on the slip. |
