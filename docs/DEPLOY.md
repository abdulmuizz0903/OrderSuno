# The online preview (Render, free plan)

The `render` branch is `main` plus a small cloud build for a public link anyone can open. It shows the real app, with a few limits a shared free server can't avoid. Every page of the preview says so in a slim blue strip, with a link back to this repo to run the full app on your own device.

A shop's own install is unchanged: `python run.py` on `main`.

## What's the same, and what's limited

| | Full app on your device (`python run.py`) | Online preview (this branch) |
|---|---|---|
| Counter, slips, bill, UPI QR, Hisaab, Purana hisaab, Setup, welcome flow | Yes | Yes |
| Screen languages | 14 | 14 |
| Reading the order | Gemini, the rules as fallback | Gemini, the rules as fallback |
| Speech to text | Sarvam, **local Whisper when offline or Sarvam fails** | Sarvam only: no offline mode |
| Login and staff accounts | Owner and staff logins | No login: every visitor owns their own counter |
| Records | Kept on disk, every day | In memory: reset when the server restarts |
| Kitchen screen on a second device | Yes | Only in another tab of the same browser |
| Speed | Your machine | A shared tenth of a CPU: a few seconds slower per order |

**One counter per browser.** The browser makes an id once and sends it with every request. Each id gets a whole shop of its own in memory: database, menu, UPI ID, operator voice and slips. Visitors never see or change each other's counter. The least recently used counter is dropped after 200; requests without an id (health checks, bots) get a throwaway counter that is never kept.

**If Sarvam fails** (no key, out of credits, outage), that turn shows an error on screen, since there's no local speech model to fall back on. **If Gemini is slow or over its limit,** the rule-based reader takes over for a minute, so orders keep working.

## Deploy

1. Push this branch: `git push origin render`.
2. On [render.com](https://render.com): **New** → **Blueprint** → connect GitHub → pick the `OrderSuno` repo. Render reads [render.yaml](../render.yaml), which deploys the `render` branch on the free plan with [Dockerfile.render](../Dockerfile.render).
3. Render asks for `SARVAM_API_KEY` and `GEMINI_API_KEY`. Paste them; they stay in Render's dashboard, never in the repo.
4. **Apply.** The first build takes a few minutes, and you get a link like `https://ordersuno.onrender.com`.

Every push to `render` redeploys on its own. An existing Render service keeps its keys.

## Keeping it up to date with `main`

```bash
git checkout render
git merge main          # the preview-only files rarely conflict
git push origin render
```

The preview-only pieces live in a few places, all switched off unless `CLOUD_ONLY` and `MULTI_COUNTER` are set (Dockerfile.render sets both): `server/app/visitors.py` and `scoped.py` (one counter per browser), the `cloud_only` branch in `Counter.transcribe`, `PREVIEW_USER` in `auth.py`, and `web/src/lib/counterId.ts` plus `components/PreviewNotice.tsx` on the screen.

## Free plan behaviour

- **Sleeps after 15 minutes without visitors.** The next visit takes about a minute to wake it. Say so next to the link ("the first load may take a minute"), or open it yourself just before judging.
- **A tenth of a CPU.** Telling voices apart runs slower than on a laptop, so expect a few extra seconds per order.
- **Connections reset now and then.** The app reconnects within seconds and the server re-sends the slips.
- **Nothing is saved across restarts.** Each wake-up starts fresh.

## Costs to watch

Every visitor's speech is transcribed on your Sarvam key (billed per second; silence is never sent). Check usage in Sarvam's dashboard during judging. Gemini Flash-Lite calls are small; if its limit is hit, the rules take over for a minute at a time.
