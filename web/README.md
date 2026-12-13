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

**No server running?** The app says so in a strip under the top bar and retries every 2 seconds. If a live server drops, the slips stay on screen while it reconnects.

## Bill settings

The operator sets the shop's UPI ID and name in **Setup → UPI**; they're saved on the server, and every bill's QR is built from that UPI ID plus the bill's exact total. Without a server value, the app falls back to two build-time variables. Copy `.env.example` to `.env.local` (ignored by git):

```bash
VITE_UPI_VPA=yourshop@okaxis       # leave unset for a demo QR that can't move money
VITE_SHOP_NAME=Sharma Chai Corner
```

## How it fits together

| Folder | What lives there |
|---|---|
| `src/state/counterSocket.ts` | The live connection: mic frames up, events down, reconnect |
| `src/state/store.ts` | Zustand store. `applyEvent()` is the one door every server event walks through. |
| `src/api/counterApi.ts` | Operator actions (confirm, paid, discard, line edits, setup), as REST calls under `/api` |
| `src/audio/` | Mic capture: an AudioWorklet that downsamples to 16 kHz PCM16 in 20 ms frames |
| `src/components/` | Rail, Slip (scribble-to-print, tear-off, `?` fixes, Anuvaad tag, Confirm locked while a `?` is left), Spike, BillSheet (UPI QR), HisaabSheet, TopBar, SetupSheet (operator voice, menu, UPI, language, account) |
| `src/pages/` | CounterPage, LoginPage, and KhataPage: past accounts at `?view=khata` |
| `src/lib/i18n.ts` | Every phrase on screen in 14 languages |
| `src/mock/` | The scripted counter scene the fake server plays |
| `src/types/contract.ts` | Types that mirror [docs/contract.md](../docs/contract.md) exactly |

Design tokens (colours, fonts, type scale) are CSS variables in `src/index.css`.
