# Demo runbook

Everything needed to run the 3-minute live demo, and to recover when something breaks on stage. The full pitch reasoning is in [plan.md](plan.md#6-demo-script-3-minutes).

**Roles:** Babar runs the device as the operator. Abdul Muizz and one friend (or a willing judge) are the customers. Nobody touches a keyboard during the demo.

## 30 minutes before

```bash
docker compose up -d --build                 # or: already running from rehearsal
curl localhost:3000/api/health               # whisper_ready, vad and speaker all true
curl -X PUT localhost:3000/api/settings -H "Content-Type: application/json" -d '{"smart_mode": true}'
```

- [ ] `missing_keys` in that last response is `[]`. If not, fix `.env`, then `docker compose up -d --force-recreate`.
- [ ] **Only one tab open on the app.** A second tab with its mic on hears the room too.
- [ ] Browser zoom at 100%, full screen, sound on (the read-back plays out loud).
- [ ] Tap **Mic chalu karo** once and allow the mic.
- [ ] **Enroll the operator's voice:** record about 10 s of Babar talking (any recorder app), then:
  ```bash
  curl -X POST localhost:3000/api/operator/enroll -F "file=@babar.m4a"
  ```
- [ ] Phone hotspot ready as backup network.
- [ ] Backup video on the laptop desktop.
- [ ] Clean slate: `curl -X POST "localhost:3000/api/reset?clear_hisaab=true"`, then reload the page.

## The 3 minutes

| Time | Beat | Who does what |
|---|---|---|
| 0:00 | **The chaos.** 15 s of real counter audio on a black screen. Ask the room: "How many chai were in that order?" | Play the clip |
| 0:20 | **The problem in one line:** "The counter person is the entire order system, and they run on memory." | Pitch |
| 0:40 | **Live.** Two customers order over each other in Hinglish. Slips scribble, then print. One changes their mind; the same slip updates. | Customers speak; Babar watches |
| | Babar asks "Maggi spicy chalega?". The "haan, par kam spicy" lands on the right slip. | Babar speaks |
| 1:40 | **Robustness, shown not claimed.** Mumble an item ("do samoosaa"); the `?` flag appears; one tap on "Samosa?" fixes it. Point at the latency line. | Customer, then Babar taps |
| 2:10 | **Close the loop.** Tap Confirm: the read-back plays in Hindi and the slip tears off onto the spike. | Babar taps |
| 2:40 | **Close.** The field-test result (3 customers, 5 turns, every slip right), what's next, and: "Take the voice away and there is no product left." | Pitch |

A script for the customers that exercises every feature:

> **C1:** "Bhaiya, do kadak chai aur ek bun maska."
> **C2:** (right after) "Ek maggi extra cheese."
> **Operator:** "Maggi spicy chalega?"
> **C2:** "Haan, par kam spicy."
> **C1:** "Nahi nahi, teen chai kar do, ek mein cheeni kam."
> **C3:** "Do samoosaa." (the `?` flag; tap to fix)

Expected slips:

- **C1:** 3 Chai kadak (1 cheeni kam), 1 Bun maska · ₹90
- **C2:** 1 Maggi extra cheese, kam spicy · ₹60
- **C3:** 2 Samosa · ₹30

## When something breaks

| Symptom | Do this |
|---|---|
| Top bar says *Connect nahi hai* | The page reconnects by itself. If it doesn't within 5 s, switch to the phone hotspot and reload. |
| Smart mode error on screen | Nothing. That turn already used basic mode; keep going and mention it ("it falls back on its own"). |
| Two customers land on one slip | Ask them to leave a breath between orders. Real overlap is a known limit; turn-taking works. |
| A wrong item appears | Tap its `?` chip if it has one; otherwise carry on and own it: "that's what the one-tap fix is for." |
| Nothing works | Open `localhost:3000/?mock=1` for the scripted counter scene, and say it's a recorded run. Or play the backup video. |

## Recording a replay of a good rehearsal

After a clean rehearsal run:

```bash
curl -X POST localhost:3000/api/replays -H "Content-Type: application/json" -d '{"name": "stage-backup"}'
```

The file lands in the server's data volume as `[{at, event}]`, the same format as the frontend's mock script. Playing it in the UI needs a small hook in `web/src/mock/mockServer.ts` (planned).
