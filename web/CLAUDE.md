# OrderSuno frontend: how we work

Babar is building the OrderSuno frontend for the Scalar x Wispr Flow hackathon, together with Claude, one small step at a time. Babar has to explain all of it in a demo video, so understanding matters as much as shipping.

## Hard boundaries
- Never touch `../server`. The backend belongs to Babar's teammate.
- The WebSocket contract in `../docs/contract.md` is frozen. Build against it exactly. If something seems missing, raise it with Babar so it goes to the teammate sync; never change it silently.
- Work on the `frontend` branch.

## Design
- Theme: "steel counter, carbon slips" from `../docs/plan.md` section 4.2. Aim for the best-looking frontend in the hackathon.
- Use the `frontend-design` skill for visual work.
- Tokens live in `src/index.css` (`@theme`). Use them; don't hard-code hex values in components.

## Step-by-step rhythm (every step)
1. **Before** writing code: explain what we're building and why, in simple words. Then wait for "go".
2. Show the code and explain the important lines.
3. Show the result in the browser pane, then **wait for Babar to say "next"**.
4. When anything new appears (a library like Zustand or Framer Motion, or an API like AudioWorklet), first give a 3-line explanation.
5. Every few steps, ask one multiple-choice question to check understanding.
6. Never run `git commit` or `git push`. When something works, tell Babar it's a good time to commit, list the files to include, and give a commit message. Babar runs the commit and push.
7. Watch the clock and warn Babar if we're falling behind.

## Build order
1. Contract types, Zustand store, mock server
2. Counter screen
3. Slip details and scribble-to-print animation
4. Mic and live WebSocket
5. Bill and UPI QR
6. Demo mode and phone layout

## Time budget (11 hours total, started 13:07 on 2026-11-30)
| Step | Target finish |
|---|---|
| 1. Types, store, mock | 14:00 |
| 2. Counter screen | 15:45 |
| 3. Slip details, scribble-to-print | 17:15 |
| 4. Mic, live WebSocket | 18:45 |
| 5. Bill, UPI QR | 19:45 (done ~20:00) |
| 6. Demo mode, phone layout | 21:30 |
| Polish and buffer | 22:45 |
| Demo video, backup video (~45 min, Babar's estimate) | 23:30 |
| Spare | 00:00 |

Decisions so far: no spoken read-back (Babar: gimmicky). Cut: noise slider, Hisaab page, print bill.
Display rule: confirmed orders stay on the rail ("Bill bana"); only paid go to the spike.

If a step runs more than ~30 minutes over, say so and suggest what to cut (P1/P2 items from plan section 0 go first).
