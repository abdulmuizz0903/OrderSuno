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
import type { Order } from '../types/contract'
import { isMockMode } from './socket'

// Operator actions. Each one is "ask the server, the server answers with
// order.updated" (over the socket too, so every screen stays in step).
// With ?mock=1 there is no server, so the mock answers locally.

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  if (!res.ok) {
    const body = await res.json().catch(() => ({}))
    throw new Error(body.detail ?? `${res.status} ${res.statusText}`)
  }
  return res.json() as Promise<T>
}

function applyOrder(order: Order) {
  useCounterStore.getState().applyEvent({ type: 'order.updated', order })
}

export async function confirmOrder(orderId: string) {
  const { orders } = useCounterStore.getState()
  const order = orders[orderId]
  if (!order) return

  if (isMockMode()) {
    applyOrder({ ...order, status: 'confirmed', updated_at: new Date().toISOString() })
    return
  }
  try {
    const res = await api<{ order: Order; read_back: { text: string; language: string } }>(
      `/orders/${orderId}/confirm`,
      { method: 'POST' },
    )
    applyOrder(res.order)
    void playReadBack(res.read_back.text, res.read_back.language)
  } catch (err) {
    useCounterStore.getState().applyEvent({ type: 'error', message: String((err as Error).message) })
  }
}

export async function acceptSuggestion(orderId: string, lineId: string) {
  if (isMockMode()) return
  const res = await api<{ orders: Order[] }>(`/orders/${orderId}/lines/${lineId}`, {
    method: 'PATCH',
    body: JSON.stringify({ accept_suggestion: true }),
  })
  res.orders.forEach(applyOrder)
}

// Read-back: Sarvam Bulbul through the server in smart mode; when the server
// says it has no voice (503, basic mode), the browser speaks it instead.
export async function playReadBack(text: string, language: string) {
  try {
    const res = await fetch('/api/tts', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, language }),
    })
    if (res.ok) {
      const url = URL.createObjectURL(await res.blob())
      const audio = new Audio(url)
      audio.onended = () => URL.revokeObjectURL(url)
      await audio.play()
      return
    }
  } catch {
    // network trouble: fall through to the browser voice
  }
  if (!('speechSynthesis' in window)) return
  const speech = new SpeechSynthesisUtterance(text)
  speech.lang = language === 'bengali' ? 'bn-IN' : language === 'english' ? 'en-IN' : 'hi-IN'
  window.speechSynthesis.speak(speech)
}

// ---------- Smart mode ----------

export interface ServerSettings {
  smart_mode: boolean
  missing_keys: string[]
  message: string | null // e.g. "Smart mode: GEMINI_API_KEY not set"
  components: Record<string, { active: string; smart: boolean; missing_key: string | null }>
}

export const getSettings = () => api<ServerSettings>('/settings')

export const setSmartMode = (smart_mode: boolean) =>
  api<ServerSettings>('/settings', { method: 'PUT', body: JSON.stringify({ smart_mode }) })
