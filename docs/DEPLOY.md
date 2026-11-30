# Deploying the online demo (Render, free plan)

This branch (`render`) adds a cloud-only build for a public link. The shop install on `main` is unchanged: `docker compose up` still runs everything locally, with no keys.

## What's different in the online build

| | Shop install (`docker compose up`) | Online demo (`Dockerfile.render`) |
|---|---|---|
| Speech to text | Whisper on the machine, Sarvam in smart mode | Sarvam Saaras v4 only |
| Reading the order | Rules, Gemini in smart mode | Gemini, with the rules as fallback |
| Smart mode | Off by default; the Smart button switches it | Always on |
| Counters | One, saved to disk | One per browser, in memory |
| Containers | Two (nginx + server) | One: FastAPI serves the app too |
| Memory | about 490 MB | about 135 MB, fits the 512 MB free plan |

**One counter per browser.** Each browser creates an id and sends it with every request, so visitors never see each other's slips and can't change each other's menu, operator voice or UPI ID. New counters start with the default menu and no UPI ID, so bills show the demo QR. Idle counters are dropped after 200.

**If Sarvam fails** (no key, out of credits, outage), that turn shows an error on screen; there is no local speech model to fall back on. **If Gemini fails**, the rule-based reader takes the turn, so orders keep working.

## Deploy

1. **Make the GitHub repo public.** Render can deploy private repos too, but the hackathon requires a public one.
2. **Push this branch:** `git push -u origin render`.
3. Go to [render.com](https://render.com) → **New** → **Blueprint** → connect GitHub → pick the `OrderSuno` repo. Render reads `render.yaml`, which deploys the `render` branch on the free plan.
4. Render asks for `SARVAM_API_KEY` and `GEMINI_API_KEY`. Paste them; they stay in Render's dashboard, never in the repo.
5. **Apply.** The first build takes a few minutes. You get a link like `https://ordersuno.onrender.com`.
6. Open it, tap **Mic chalu karo**, record the operator voice in **Setup → Awaaz**, and order something.

Every push to the `render` branch redeploys automatically.

## Free plan behaviour

- **Sleeps after 15 minutes without visitors.** The next visit takes about a minute to wake it. Say so next to the link in your submission ("the first load may take a minute"), or open it yourself just before judging.
- **0.1 CPU.** Telling voices apart runs slower than on a laptop, so expect a few extra seconds per order.
- **Connections reset now and then.** The app reconnects within 2 seconds and the server re-sends the slips, so nothing is lost except a sentence spoken at that exact moment.
- **Nothing is saved across restarts.** Each wake-up starts fresh, which suits a demo.

## Costs to watch

Every visitor's speech is transcribed on your Sarvam key, at ₹30 per hour of audio (billed per second, silence is never sent). Check usage in Sarvam's dashboard during judging. Gemini Flash-Lite calls are small; if its rate limit is hit, the rules take over.
