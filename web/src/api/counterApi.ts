import { useCounterStore } from '../state/store'
import type { Order, OrderLine } from '../types/contract'

// Operator actions. Each one is "ask the server; the server answers with
// order.updated over the socket". In demo mode we play the server's part locally.
//
// If the server is live but hasn't built that endpoint yet (404 / 405 / 501),
// we also do it locally, so nothing gets stuck during the hackathon.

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

// Confirm locks the order (contract: POST /orders/{id}/confirm).
export const confirmOrder = (orderId: string) =>
  act(orderId, { method: 'POST', path: `/orders/${orderId}/confirm` }, (o) => ({ ...o, status: 'confirmed' }), 'Confirm')

// Paid closes it (contract: POST /orders/{id}/paid).
export const markPaid = (orderId: string) =>
  act(orderId, { method: 'POST', path: `/orders/${orderId}/paid` }, (o) => ({ ...o, status: 'paid' }), 'Paid')

// Discard drops it (contract: POST /orders/{id}/discard).
export const discardOrder = (orderId: string) =>
  act(orderId, { method: 'POST', path: `/orders/${orderId}/discard` }, (o) => ({ ...o, status: 'discarded' }), 'Discard')

// ---------- Line edits (contract: PATCH /orders/{id}/lines/{line_id}) ----------
// Body shape isn't frozen yet; we send { quantity } or { accept_suggestion: true }.
// The server recomputes prices. Locally we keep the same price per unit.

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
    { method: 'PATCH', path: `/orders/${orderId}/lines/${lineId}`, body: { quantity } },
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
    { method: 'PATCH', path: `/orders/${orderId}/lines/${lineId}`, body: { accept_suggestion: true } },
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
