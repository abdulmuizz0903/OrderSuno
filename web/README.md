# OrderSuno web app

The counter screen: a React app styled like a real order counter, with a steel rail, carbon-copy slips and a bill spike. It streams the mic to the backend and draws whatever the server says.

## Run

```bash
npm install
npm run dev            # http://localhost:5173
```

| Command | What it does |
|---|---|
| `npm run dev` | Dev server. `/api` and `/ws` are proxied to the backend on `localhost:8000` (change it with `SERVER_URL=…`). |
| `npm run dev:phone` | Same, over HTTPS on your Wi-Fi, because phones only allow the mic on `https://` pages. Open `https://<laptop-ip>:5173`. |
| `npm run fake-server` | A stand-in backend on port 8000 that plays a scripted counter scene, for working on the UI without Python. |
| `npm run build` | Type-check and build to `dist/`. |
| `npm run lint` | ESLint. |

**No server running?** The app waits 3 seconds, then plays a demo scene, clearly labelled "Demo data", with a button to reconnect. If a live server drops, the slips stay on screen and it keeps retrying.

## Bill settings

The bill's UPI QR reads two build-time variables. Copy `.env.example` to `.env.local` (ignored by git):

```bash
VITE_UPI_VPA=yourshop@okaxis       # leave unset for a demo QR that can't move money
VITE_SHOP_NAME=Sharma Chai Corner
```

In Docker, set the same two variables in the root `.env`.

## How it fits together

| Folder | What lives there |
|---|---|
| `src/state/counterSocket.ts` | The live connection: mic frames up, events down, reconnect, demo fallback |
| `src/state/store.ts` | Zustand store. `applyEvent()` is the one door every server event walks through. |
| `src/api/counterApi.ts` | Operator actions (confirm, paid, discard, line edits, smart mode), as REST calls under `/api` |
| `src/audio/` | Mic capture: an AudioWorklet that downsamples to 16 kHz PCM16 in 20 ms frames |
| `src/components/` | Rail, Slip (scribble-to-print, tear-off), Spike, BillSheet (UPI QR), HisaabSheet, TopBar |
| `src/mock/` | The scripted demo scene, shared by demo mode and the fake server |
| `src/types/contract.ts` | Types that mirror [docs/contract.md](../docs/contract.md) exactly |

Design tokens (colours, fonts, type scale) are CSS variables in `src/index.css`.
