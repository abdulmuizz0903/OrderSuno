import { useCounterStore } from '../state/store'
import type { Order, OrderLine } from '../types/contract'

// Operator actions. Each one is "ask the server; the server answers with
// order.updated over the socket". In demo mode we play the server's part locally.
//
// If the server answers 404 / 405 / 501 (an older or stand-in server without
// that endpoint), we also do it locally, so the counter never gets stuck.

type Outcome = 'done' | 'not-built' | 'failed'
const NOT_BUILT = [404, 405, 501]

async function send(method: 'POST' | 'PATCH', path: string, body?: unknown): Promise<Outcome> {
  try {
    const res = await fetch(path, {
      method,
      headers: body ? { 'content-type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
    })
    if (res.ok) return 'done'
    if (NOT_BUILT.includes(res.status)) return 'not-built'
    return 'failed'
  } catch {
    return 'failed' // server unreachable
  }
}

// Locally: pretend the server changed the order and sent the full order back.
function applyLocally(order: Order) {
  const total = Math.round(order.lines.reduce((sum, l) => sum + l.line_total, 0) * 100) / 100
  useCounterStore.getState().applyEvent({
    type: 'order.updated',
    order: { ...order, total, updated_at: new Date().toISOString() },
  })
}

// Ask the server; if it's not live or hasn't built this yet, apply `local` on screen.
async function act(
  orderId: string,
  request: { method: 'POST' | 'PATCH'; path: string; body?: unknown },
  local: (order: Order) => Order,
  label: string,
): Promise<boolean> {
  const { orders, source, applyEvent } = useCounterStore.getState()
  const order = orders[orderId]
  if (!order) return false

  const outcome = source === 'live' ? await send(request.method, request.path, request.body) : 'not-built'
  if (outcome === 'done') return true // the server's order.updated updates the slip
  if (outcome === 'not-built') {
    if (source === 'live') console.warn(`${request.path} not on the server yet; doing it on this screen only`)
    applyLocally(local(order))
    return true
  }
  applyEvent({ type: 'error', message: `${label} nahi hua. Dobara dabayein.` })
  return false
}

// ---------- Status ----------

// Confirm locks the order (POST /api/orders/{id}/confirm).
export const confirmOrder = (orderId: string) =>
  act(orderId, { method: 'POST', path: `/api/orders/${orderId}/confirm` }, (o) => ({ ...o, status: 'confirmed' }), 'Confirm')

// Paid closes it and writes it to the day's hisaab (POST /api/orders/{id}/paid).
export const markPaid = (orderId: string) =>
  act(orderId, { method: 'POST', path: `/api/orders/${orderId}/paid` }, (o) => ({ ...o, status: 'paid' }), 'Paid')

// Discard drops it (POST /api/orders/{id}/discard).
export const discardOrder = (orderId: string) =>
  act(orderId, { method: 'POST', path: `/api/orders/${orderId}/discard` }, (o) => ({ ...o, status: 'discarded' }), 'Discard')

// ---------- Line edits (PATCH /api/orders/{id}/lines/{line_id}) ----------
// We send { quantity } or { accept_suggestion: true }; the server recomputes
// prices. Locally (demo mode) we keep the same price per unit.

function updateLine(order: Order, lineId: string, change: (line: OrderLine) => OrderLine | null): Order {
  const lines = order.lines.flatMap((line) => {
    if (line.id !== lineId) return [line]
    const next = change(line)
    return next ? [next] : [] // null = remove the line
  })
  return { ...order, lines }
}

export const setQuantity = (orderId: string, lineId: string, quantity: number) =>
  act(
    orderId,
    { method: 'PATCH', path: `/api/orders/${orderId}/lines/${lineId}`, body: { quantity } },
    (o) =>
      updateLine(o, lineId, (line) =>
        quantity <= 0
          ? null
          : {
              ...line,
              quantity,
              line_total: Math.round((line.line_total / line.quantity) * quantity * 100) / 100,
            },
      ),
    'Badlav',
  )

export const removeLine = (orderId: string, lineId: string) => setQuantity(orderId, lineId, 0)

// One tap on "Samosa?": the line becomes Samosa, no longer flagged.
export const acceptSuggestion = (orderId: string, lineId: string) =>
  act(
    orderId,
    { method: 'PATCH', path: `/api/orders/${orderId}/lines/${lineId}`, body: { accept_suggestion: true } },
    (o) =>
      updateLine(o, lineId, (line) => ({
        ...line,
        name: line.suggestion ?? line.name,
        menu_item_id: line.menu_item_id ?? line.suggestion?.toLowerCase() ?? null,
        needs_review: false,
        suggestion: null,
        confidence: 1,
      })),
    'Badlav',
  )

// ---------- Smart mode (GET / PUT /api/settings) ----------
// Basic mode runs on local models with no keys. Smart mode swaps in Sarvam and
// Gemini; a part whose key is missing is named in `message` and stays on basic.

export interface ServerSettings {
  smart_mode: boolean
  missing_keys: string[]
  message: string | null // e.g. "Smart mode: GEMINI_API_KEY not set"
  components: Record<string, { active: string; smart: boolean; missing_key: string | null }>
}

async function settingsRequest(init?: RequestInit): Promise<ServerSettings> {
  const res = await fetch('/api/settings', { ...init, headers: { 'content-type': 'application/json' } })
  if (!res.ok) throw new Error(`Settings: ${res.status}`)
  return res.json() as Promise<ServerSettings>
}

export const getSettings = () => settingsRequest()

export const setSmartMode = (smart_mode: boolean) =>
  settingsRequest({ method: 'PUT', body: JSON.stringify({ smart_mode }) })
