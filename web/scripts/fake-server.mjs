// A stand-in for the real backend, for testing the frontend's live path only.
// It speaks the frozen contract (../docs/contract.md):
//   - accepts /ws/counter, checks every audio frame is 20 ms of 16 kHz PCM16 (640 bytes)
//   - logs pause / resume
//   - plays the same demo story as the mock, as real socket events
//   - POST /orders/{id}/confirm confirms an order and sends order.updated back
//
// Run:  npm run fake-server      (port 8000, same as FastAPI's default)

import http from 'node:http'
import { WebSocketServer } from 'ws'
// Node 24 runs TypeScript files directly, so we reuse the mock's story as-is.
import { demoScript } from '../src/mock/script.ts'

const PORT = Number(process.env.PORT ?? 8000)
const FRAME_BYTES = 640 // 320 samples × 2 bytes = 20 ms at 16 kHz
const REPORT_EVERY = 5 // seconds

const orders = new Map() // latest version of every order we've sent, by id
const counters = new Set() // connected browser tabs

function send(ws, event) {
  if (event.type === 'order.updated') orders.set(event.order.id, event.order)
  if (ws.readyState === ws.OPEN) ws.send(JSON.stringify(event))
}

const broadcast = (event) => counters.forEach((ws) => send(ws, event))

// ---------- REST: confirm ----------
const server = http.createServer((req, res) => {
  const match = req.method === 'POST' && req.url?.match(/^\/orders\/([^/]+)\/confirm$/)
  if (!match) return res.writeHead(404).end()

  const order = orders.get(match[1])
  if (!order) return res.writeHead(404).end()

  broadcast({
    type: 'order.updated',
    order: { ...order, status: 'confirmed', updated_at: new Date().toISOString() },
  })
  const readback = `${order.lines.map((l) => `${l.quantity} ${l.name}`).join(', ')}. Total ${order.total} rupaye.`
  console.log(`✓ confirmed ${order.id} (${order.customer_id}): ${readback}`)
  res.writeHead(200, { 'content-type': 'application/json' }).end(JSON.stringify({ readback }))
})

// ---------- WebSocket: audio in, events out ----------
const wss = new WebSocketServer({ server, path: '/ws/counter' })

wss.on('connection', (ws) => {
  counters.add(ws)
  console.log('● counter connected, playing the demo story')

  let frames = 0
  let wrongSize = 0
  let loudest = 0

  ws.on('message', (data, isBinary) => {
    if (isBinary) {
      frames++
      if (data.length !== FRAME_BYTES) wrongSize++
      for (let i = 0; i + 1 < data.length; i += 2) loudest = Math.max(loudest, Math.abs(data.readInt16LE(i)))
      return
    }
    console.log('←', data.toString()) // { "type": "pause" } or { "type": "resume" }
  })

  // Every few seconds: is audio arriving, at the right rate and size, and is it voice?
  const report = setInterval(() => {
    const perSecond = (frames / REPORT_EVERY).toFixed(1)
    const level = '█'.repeat(Math.round((loudest / 32767) * 20)).padEnd(20, '·')
    const sizes = wrongSize ? `  ✗ ${wrongSize} frames not ${FRAME_BYTES} bytes` : '  all frames 640 bytes'
    console.log(`  audio ${perSecond} frames/s (want 50)${sizes}  loudest ${level}`)
    frames = wrongSize = loudest = 0
  }, REPORT_EVERY * 1000)

  const story = demoScript.map(({ at, event }) => setTimeout(() => send(ws, event), at))

  ws.on('close', () => {
    counters.delete(ws)
    clearInterval(report)
    story.forEach(clearTimeout)
    console.log('○ counter disconnected')
  })
})

server.listen(PORT, () => {
  console.log(`Fake OrderSuno server on http://localhost:${PORT}  (ws: /ws/counter)`)
})
