# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Primary: the stall operator.** The person behind the counter at a chai stall, dhaba, canteen or sweet shop in India. They glance at the screen while serving, often with busy or dirty hands, in a loud, crowded rush hour. They confirm orders, show the UPI QR, mark them paid, and fix the occasional flagged line with one tap.
- **Secondary: the owner.** Checks the day's sales (Hisaab), earlier days (Purana hisaab), staff accounts, menu, UPI and the operator's voice in Setup. Often the same person as the operator.
- **Secondary: the kitchen.** Reads slips on a separate read-only screen (`?view=kitchen`), at a distance.
- **Customers never touch the screen.** They just talk; they may see the bill's UPI QR.

## Product Purpose

OrderSuno is a voice-first order pad for busy Indian counters. A phone or tablet on the counter listens to everyone ordering at once, tells customers apart by voice, and keeps one live, priced slip per customer, in Hinglish, Indian languages and English. The operator's job shrinks to: glance, Confirm, show the UPI QR, Paid. Every order is recorded with who handled it.

Success: the operator never has to remember or type an order; no wrong item or wrong price reaches a bill; the owner can see every order and every day's accounts.

## Positioning

The only order system that fits how a counter already works: nobody types and nobody changes how they order. It listens to the whole counter, separates customers by voice, follows changes of mind ("nahi nahi, chaar samose"), takes orders in the customer's own language, and never lets AI decide a price (the server prices everything from the menu; unclear items are flagged at ₹0 and block the bill until settled).

## Operating Context

- Rush hour at a counter: noise, several customers talking over each other, operator serving food at the same time.
- Device: a phone or a tablet on the counter, used equally; both layouts matter. Also a second screen for the kitchen.
- Glance-first: the operator reads from arm's length and taps with a thumb or knuckle.
- Network can be slow or absent; the app keeps working on local models.
- Built at the Scalar × Wispr Flow hackathon; judged in a live 3-minute demo (docs/DEMO.md, private).

## Capabilities and Constraints

- Live surfaces: login and first-run owner setup; the counter screen (top bar with mic status, rail of customer slips, scribble-to-print handwriting, flagged lines with one-tap fix, Confirm/Edit, stale "Customer chala gaya?" prompt, noise warning); bill sheet with UPI QR and Paid (tear-off onto the spike); Hisaab sheet (today); Purana hisaab page (`?view=khata`, past days, CSV); Setup sheet (Awaaz operator voice, Menu editor, UPI, Bhasha language, Account and staff); kitchen view (`?view=kitchen`).
- Customer slips are identified as C1, C2… with one of four clip colours (marigold, parrot, rani, peacock) from the event contract (docs/contract.md).
- Screen text in 14 languages (Hinglish default, English, 12 Indian scripts) via `web/src/lib/i18n.ts`; every new phrase needs all 14.
- Stack: React 19, TypeScript, Vite, Tailwind 4 (tokens in `web/src/index.css` `@theme`), Zustand, Framer Motion. Served by the FastAPI server on port 8000 (`python run.py`).
- The server is the only source of truth for orders; the screen only renders events and calls REST actions.
- Terminology: slip, rail, spike, hisaab, khata, Anuvaad (translated), "?" (needs review).

## Brand Commitments

- Name: OrderSuno ("order, listen"). Logo image in README.
- Voice: plain, warm, Hinglish-first on screen ("Mic chalu karo", "Hisaab", "Bill bana"), operator-facing, never technical.
- **Keep the "steel counter, carbon slips" world** (confirmed by the user on 2026-12-13, after seeing a dhaba-chalkboard, a railway-chart and a plain billing-app direction): brushed steel ground and rail, yellow carbon-copy slips on bulldog clips in truck-art colours (marigold, parrot, rani, peacock), the bill spike, the ruled khata page for hisaab, Kalam handwriting for what was heard. Work on it is refinement: better buttons, hierarchy, consistency and finish, not a new look.

## Evidence on Hand

- A real counter field recording result: 3 customers, 5 turns, 3 correct slips (README).
- Measured latencies (README) and 114 automated tests.
- Real counter test sessions in December 2026 (docs/PROBLEMS.md, "Built on a real counter").
- No customer testimonials, pricing, usage numbers or press exist; do not invent them.

## Product Principles

1. **Glance, don't read.** The operator understands the state of every customer in one look from arm's length.
2. **One tap per decision.** Confirm, fix, Paid: never typing during service.
3. **Never bill a guess.** Uncertainty is always visible and always blocks money.
4. **Fit the counter, don't change it.** Customers and operators keep doing what they already do.
5. **Every language belongs.** Customers order in theirs; staff read the screen in theirs.

## Accessibility & Inclusion

- Operators may have limited literacy in English; Hinglish and 14 screen languages, icons and colour must never be the only signal.
- Large text (17 px minimum) and 48 px touch targets; readable at arm's length in bright, noisy conditions.
- Respect reduced motion (already enforced app-wide).
