import { counterHeaders } from '../lib/counterId'
import { useCounterStore, type ServerSettings, type Shop } from '../state/store'
import type { Order, OrderLine, Unit } from '../types/contract'

// Operator actions. Each one is "ask the server; the server answers with
// order.updated over the socket". Every screen then updates together.
//
// If the server answers 404 / 405 / 501 (an older or stand-in server without
// that endpoint), we also do it locally, so the counter never gets stuck.

type Outcome = 'done' | 'not-built' | 'failed'
const NOT_BUILT = [404, 405, 501]

async function send(method: 'POST' | 'PATCH', path: string, body?: unknown): Promise<Outcome> {
  try {
    const res = await fetch(path, {
      method,
      headers: { ...counterHeaders(), ...(body ? { 'content-type': 'application/json' } : {}) },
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

  if (source !== 'live') {
    // No server, no change: a bill marked paid on this screen alone would disagree with the hisaab.
    applyEvent({ type: 'error', message: `${label} nahi hua: server se connect nahi hai.` })
    return false
  }
  const outcome = await send(request.method, request.path, request.body)
  if (outcome === 'done') return true // the server's order.updated updates the slip
  if (outcome === 'not-built') {
    console.warn(`${request.path} not on this server; doing it on this screen only`)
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
// prices. Locally (stand-in server) we keep the same price per unit.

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

async function settingsRequest(init?: RequestInit): Promise<ServerSettings> {
  const res = await fetch('/api/settings', { ...init, headers: { ...counterHeaders(), 'content-type': 'application/json' } })
  if (!res.ok) throw new Error(`Settings: ${res.status}`)
  return res.json() as Promise<ServerSettings>
}

export const getSettings = () => settingsRequest()

export const setSmartMode = (smart_mode: boolean) =>
  settingsRequest({ method: 'PUT', body: JSON.stringify({ smart_mode }) })

// ---------- Counter setup: shop, operator voice, menu ----------

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, { ...init, headers: { ...counterHeaders(), ...(init?.headers as Record<string, string>) } })
  if (!res.ok) {
    // FastAPI errors are { detail: "…" }; validation errors put a list there.
    const body = await res.json().catch(() => ({}))
    const detail = Array.isArray(body.detail) ? body.detail.map((d: { msg: string }) => d.msg).join(', ') : body.detail
    throw new Error(String(detail ?? `${res.status} ${res.statusText}`).replace(/^Value error, /, ''))
  }
  return res.json() as Promise<T>
}

const putJson = (body: unknown): RequestInit => ({
  method: 'PUT',
  headers: { 'content-type': 'application/json' },
  body: JSON.stringify(body),
})

// Called when the socket opens: what the bill and the enrollment prompt need.
export async function loadCounterSetup() {
  const store = useCounterStore.getState()
  try {
    const [shop, operator] = await Promise.all([
      json<Shop>('/api/shop'),
      json<{ enrolled: boolean }>('/api/operator'),
    ])
    store.setShop(shop)
    store.setOperatorEnrolled(operator.enrolled)
  } catch {
    // An older server without these endpoints: the bill falls back to the build-time UPI ID.
  }
}

export async function saveShop(shop: Shop) {
  const saved = await json<Shop>('/api/shop', putJson(shop))
  useCounterStore.getState().setShop(saved)
  return saved
}

// The operator's voice: raw PCM16 16 kHz mono frames, straight from the mic.
export async function enrollOperator(frames: ArrayBuffer[]) {
  const blob = new Blob(frames, { type: 'application/octet-stream' })
  const form = new FormData()
  form.append('file', blob, 'operator.pcm')
  const result = await json<{ enrolled: boolean; seconds: number }>('/api/operator/enroll', {
    method: 'POST',
    body: form,
  })
  useCounterStore.getState().setOperatorEnrolled(true)
  return result
}

export async function forgetOperator() {
  await json('/api/operator/enroll', { method: 'DELETE' })
  useCounterStore.getState().setOperatorEnrolled(false)
}

export interface MenuItem {
  id: string
  name: string
  price: number
  unit: Unit
  aliases: string[]
  modifiers: string[]
  modifier_prices: Record<string, number>
}

export const getMenu = () => json<{ items: MenuItem[] }>('/api/menu')

export const saveMenu = (items: MenuItem[]) => json<{ items: MenuItem[] }>('/api/menu', putJson({ items }))
