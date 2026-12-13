# The problem, and how OrderSuno solves it

India runs on counters: chai stalls, dhabas, canteens, sweet shops, kirana stores. Millions of them, and nearly all share one order system: **the memory of the person behind the counter.** At rush hour that system breaks, and everyone pays for it: the customer, the operator, the kitchen and the owner.

OrderSuno replaces memory with a phone that listens. This page is the case for it: what goes wrong at a counter today, how OrderSuno fixes each problem, what it fixes that we didn't even set out to fix, and the honest edges of what it does today.

- [What goes wrong at a counter today](#what-goes-wrong-at-a-counter-today)
- [How OrderSuno solves it](#how-ordersuno-solves-it)
- [What it fixes that we didn't set out to fix](#what-it-fixes-that-we-didnt-set-out-to-fix)
- [Built on a real counter](#built-on-a-real-counter)
- [Why existing tools don't solve this](#why-existing-tools-dont-solve-this)
- [Where it is today, and where it goes next](#where-it-is-today-and-where-it-goes-next)

---

## What goes wrong at a counter today

It's 1 pm. Three people order at once:

> "Bhaiya teen samose aur teen chai." "Mere liye do parathe aur do coffee." "Bhaiya, chaar samose kar dijiye." "Meri ek coffee cheeni ke bagair."

One person has to hear all of it, keep it apart, remember the change of mind, shout it to the kitchen, add it up, and take the money. Here is what that costs.

| Who | The problem today | What it costs |
|---|---|---|
| **Customer** | Their order is mixed up with the next person's, or the change of mind is forgotten ("I said *four* samosas"). | Wrong food, a wait, a remake, an argument. |
| **Customer** | They order in Tamil at a Hindi-speaking stall, or in Bengali at a Punjabi dhaba. | Pointing, repeating, getting the wrong thing, or not ordering at all. |
| **Operator** | Five orders in their head, changing every few seconds, while also cooking or handing over food. | Mistakes under pressure, stress, and no way to go faster. |
| **Operator** | Hands are full or dirty. A POS screen needs typing. | POS apps go unused at exactly the moment they're needed. |
| **Kitchen** | Orders arrive by shouting across a noisy room. | Missed items, duplicates, food made twice or not at all. |
| **Owner** | No record of what was ordered, only what cash is in the drawer. | Leakage nobody can see, an evening hisaab that never adds up, no idea what sold or when. |
| **Owner** | A new worker needs weeks to memorise the menu, prices and regulars. | Slow service while they learn, and dependence on one experienced person. |
| **Owner** | Prices are added up in someone's head. | Undercharging, overcharging, and disputes at payment. |

**The root cause is the same every time:** the order lives only in someone's memory, so it can't be seen, checked, shared or kept.

---

## How OrderSuno solves it

Put a phone on the counter. Everyone keeps talking exactly as they do now. OrderSuno listens to the whole counter and keeps **one live slip per customer**, written as they speak, priced from the menu, and billed in one tap.

| Problem | How OrderSuno solves it | Proof it works |
|---|---|---|
| **Orders mixed between customers** | Tells customers apart **by voice** and gives each their own slip, even when the next person starts talking 0.4 s after the last one stopped. | Our real counter recording: 3 customers, 5 turns, 3 correct slips. |
| **Forgotten changes of mind** | Each new sentence updates the customer's whole order. "Nahi nahi, chaar samose kar dijiye" changes 3 to 4; it never adds a second line. | Built into how every order is read: the reader returns the full order, never a "diff". |
| **"Only some of them"** | "Teen chai, ek mein cheeni kam" becomes `3 Chai (1 cheeni kam)`. | Covered by automated tests. |
| **The operator's questions** | The operator's voice, recorded once in Setup, is recognised and never becomes an order, but it's used as context: after "Maggi spicy chalega?", "haan, par kam spicy" lands on that Maggi. | Covered by automated tests. |
| **Ordering in another language** | Customers order in **13 languages** (Hindi, Bengali, Tamil, Telugu, Kannada, Malayalam, Marathi, Gujarati, Punjabi, Odia, Assamese, Urdu, English, and any mix). The slip shows the menu item, with an **Anuvaad · காபி** tag so the operator sees a translation happened. | Hindi, Bengali and Kannada orders taken at our test counter; the reader and its training data cover all 13. |
| **Hands full, no time to type** | Nothing to type. The operator glances, taps **Confirm**, shows the QR, taps **Paid**. | Two taps per order (Confirm, Paid), 48 px touch targets, works on a phone. |
| **Adding up prices in your head** | Every rupee is computed by the server from the menu. The AI never sees a price, so it can't get one wrong. | One file is the only code that produces a rupee figure. |
| **Guessing at unclear words** | A mumbled or unknown item gets a red **?**, costs ₹0, and the slip **can't be billed** until the operator taps the suggestion (**Samosa?**) or removes it. Nothing is ever guessed onto a bill. | Enforced on the screen and on the server. |
| **Shouting to the kitchen** | A **kitchen screen** (`?view=kitchen`) shows every slip as it's spoken, in big type. | Every screen gets every update live. |
| **Payment disputes** | **Confirm** opens a bill with a UPI QR for the exact amount, straight to the shop's UPI ID. | Live in the app today. |
| **No records** | Every order is saved the moment it changes, with who confirmed and billed it. **Hisaab** shows today; **Purana hisaab** shows any earlier day, with every order and a CSV for Excel. | Survives restarts and counter resets. |
| **Training new staff** | The slip knows the menu and the prices. A new worker taps **Confirm**; they don't need to memorise anything. The screen is in **14 languages**, so they can read it in theirs. | Hinglish, English and 12 Indian languages, chosen per phone. |

### It keeps working when things go wrong

A counter can't stop because the internet is slow. Every part has a backup that takes over on its own:

| If this happens | OrderSuno does this |
|---|---|
| No internet, no API keys | Runs **entirely on the device**: local speech recognition and a local order reader. |
| Gemini is slow or hits its usage limit | The local reader takes over instantly for the next minute, then Gemini is tried again. Customers never wait on a struggling server. |
| Sarvam speech recognition fails | Local Whisper transcribes that turn instead. |
| The server drops | The slips stay on screen, and it reconnects and catches up by itself. |
| A loud road or generator | Warns "too noisy" so the operator knows why. |
| A customer walks away | After 2 minutes asks "Customer chala gaya?" with Keep and Discard. |

---

## What it fixes that we didn't set out to fix

We built OrderSuno to stop orders getting lost. Once every order is captured, a lot more comes with it for free.

- **Leakage becomes visible.** Every order is recorded with who confirmed it and who billed it. The owner can compare what was ordered with what was paid, by person, by day. At most counters today that isn't possible at all.
- **The shop gets a sales history.** Day-by-day records of every order, exportable to Excel. That's the kind of history a lender or an accountant asks for, and most small counters have none.
- **The owner learns what sells, and when.** Best sellers, average bill and every item sold on screen, plus sales by hour in the records: the information a chain uses to plan stock and staff, available to a single chai stall.
- **A built-in accuracy score.** Every order the operator had to correct is counted (`edit_rate` in the hisaab), so the shop and we can see how well the counter is being understood, day by day.
- **Customers from anywhere feel welcome.** A migrant worker or a tourist can order in their own language and get exactly what they asked for. The operator sees the translation and can confirm it.
- **Staff can read the screen in their language.** The operator and the kitchen each pick their own of the 14 screen languages, so the shop can hire for skill, not for which language they read.
- **Less food waste.** Fewer wrong orders means fewer remakes.
- **Hygiene.** Hands-free ordering: nobody touches a shared screen with food on their hands.
- **Less dependence on one person.** The menu and prices live in the app, not in the head of the one worker who's been there ten years.
- **Privacy by design.** No audio is ever stored. Voices are kept only as numbers in memory, for as long as they're useful, and a restart wipes them. The shop's records stay on the shop's own device.
- **Affordable.** It runs on hardware the shop already has, with no subscription required: no API keys are needed at all.

---

## Built on a real counter

We tested OrderSuno at a real counter with real customers, and every lesson went straight back into the product. Each of these is shipped and covered by automated tests.

| What real customers did | What we built so it just works |
|---|---|
| A customer who'd already paid came back and ordered again. | They get a **fresh slip under a new number**. Nothing is ever added to a bill that's already been paid. |
| Several people ordered back to back, some sounding alike. | **Every voice decision is logged** (numbers only, never audio), so the matching is tuned from real use, and `scripts/voices.py` measures any recording. A mixed or split slip is fixed in one tap. |
| A customer said "मेरी एक coffee चीनी के बगैर।" (one coffee without sugar). | The Hindi full stop "।" was read as part of the word, which hid "without sugar" and billed 1 kg of Sugar. It now ends the word, so the slip shows **2 Coffee (1 bina cheeni)**. |
| Customers asked for things not on the menu: "paneer tikka", "masala dosa", "diet coke". | The item keeps its **full name**, costs **₹0**, and the bill is **locked** until the operator settles it with one tap. An off-menu item can never sneak onto a bill at the wrong price. |
| Customers ordered in Hindi, Bengali and Kannada at the same counter. | The slip keeps **the customer's own words in their own script** and marks translations with an **Anuvaad** tag. |
| The cloud model slowed down at peak time. | **Automatic fallback** to the local reader for a minute at a time, so no customer waits on a slow server. |
| The owner asked, "Where's yesterday's hisaab?" | **Purana hisaab:** every earlier day, every order, who handled it, and a CSV download. |
| Setting up needed technical knowledge. | **One command,** `python run.py`, sets everything up and starts the whole app on one port. |

---

## Why existing tools don't solve this

| | Memory and shouting | POS / billing app | Ordering app or QR menu | **OrderSuno** |
|---|---|---|---|---|
| Works at rush hour, hands full | Yes, badly | No: someone has to type | Only if every customer has a phone and uses it | **Yes: everyone just talks** |
| Keeps several customers apart | No | One order at a time | Yes | **Yes, by voice** |
| Handles changes of mind | Depends on memory | Edit by hand | Edit by hand | **Automatic** |
| Customer's own language | Only if the operator speaks it | No | Sometimes | **13 spoken languages** |
| Records and day's accounts | No | Yes | Yes | **Yes, with who did what** |
| Works offline, no subscription | Yes | Varies | No | **Yes** |
| Changes how the counter works | No | Yes: someone becomes a typist | Yes: customers must change | **No: nobody changes anything** |

**OrderSuno is the only one that fits how a counter already works.** Nobody learns anything new: customers order the way they always have, and the operator taps instead of remembering.

---

## Where it is today, and where it goes next

OrderSuno works end to end today: live voice in, priced slips out, UPI bill, records. These are the edges we know about, each with what already covers it in the product and what comes next.

| Edge | What covers it today | Next |
|---|---|---|
| **Two people speaking on the very same words** (true overlap, not just quick turn-taking) | The operator moves the line or merges the two slips. Quick turn-taking, the common case, is handled automatically. | A speech separation model. |
| **Voice matching is tuned on our test sessions so far** | Every live decision is logged, numbers only, so the thresholds can be tuned from real sessions. Any slip can be fixed in one tap. | Tune on recordings with more customers and more counters. |
| **Small talk can open an empty slip** | Empty slips are hidden from the rail, so the operator never sees clutter. | Open a slip only once a customer names an item. |
| **Rare menu words in less common languages** | The menu editor lets the shop add the words its customers use, in any script; Gemini covers the rest. | A labelled test set of real orders in every supported language. |
| **Best speed needs internet** | Fully offline mode works today on the shop's own device, a few seconds slower per order. | Our fine-tuned Gemma 4 E2B model on a small local GPU box: cloud speed with no internet. |
| **One counter per server** | Exactly right for a stall: every screen at the counter (operator, kitchen, owner) stays in step. | Several counters for chains and food courts. |
| **Move or merge slips from the screen** | The server already supports both. | Buttons on the slip. |

**The bottom line:** OrderSuno already takes a noisy, multilingual rush-hour counter from memory to a priced, billed and recorded order, with nobody changing how they work. Everything above makes it better, not possible.
