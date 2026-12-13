import { useCounterStore, type ServerSettings, type Shop } from '../state/store'
import { apiFetch } from './auth'
import type { Unit } from '../types/contract'

// Operator actions. Each one asks the server; the server answers with
// order.updated over the socket, and every screen updates together.
//
// Only the server changes an order. If it refuses (a lost order after a
// restart, a bill already paid), we show its reason and change nothing,
// so the screen can never disagree with the day's hisaab.

async function act(
  orderId: string,
  request: { method: 'POST' | 'PATCH'; path: string; body?: unknown },
  label: string,
): Promise<boolean> {
  const { orders, source, applyEvent } = useCounterStore.getState()
  if (!orders[orderId]) return false

  if (source !== 'live') {
    applyEvent({ type: 'error', message: `${label} nahi hua: server se connect nahi hai.` })
    return false
  }
  try {
    const res = await apiFetch(request.path, {
      method: request.method,
      headers: request.body ? { 'content-type': 'application/json' } : undefined,
      body: request.body ? JSON.stringify(request.body) : undefined,
    })
    if (res.ok) return true // the server's order.updated moves the slip
    const body = await res.json().catch(() => ({}))
    const reason = typeof body.detail === 'string' ? body.detail : `server ne mana kiya (${res.status})`
    applyEvent({ type: 'error', message: `${label} nahi hua: ${reason}` })
  } catch {
    applyEvent({ type: 'error', message: `${label} nahi hua: server tak nahi pahuncha.` })
  }
  return false
}

// ---------- Status ----------

// Confirm locks the order (POST /api/orders/{id}/confirm).
export const confirmOrder = (orderId: string) =>
  act(orderId, { method: 'POST', path: `/api/orders/${orderId}/confirm` }, 'Confirm')

// Paid closes it and writes it to the day's hisaab (POST /api/orders/{id}/paid).
export const markPaid = (orderId: string) =>
  act(orderId, { method: 'POST', path: `/api/orders/${orderId}/paid` }, 'Paid')

// Discard drops it (POST /api/orders/{id}/discard).
export const discardOrder = (orderId: string) =>
  act(orderId, { method: 'POST', path: `/api/orders/${orderId}/discard` }, 'Discard')

// ---------- Line edits (PATCH /api/orders/{id}/lines/{line_id}) ----------
// We send { quantity } or { accept_suggestion: true }; the server recomputes prices.

export const setQuantity = (orderId: string, lineId: string, quantity: number) =>
  act(orderId, { method: 'PATCH', path: `/api/orders/${orderId}/lines/${lineId}`, body: { quantity } }, 'Badlav')

export const removeLine = (orderId: string, lineId: string) => setQuantity(orderId, lineId, 0)

// One tap on "Samosa?": the line becomes Samosa, no longer flagged.
export const acceptSuggestion = (orderId: string, lineId: string) =>
  act(
    orderId,
    { method: 'PATCH', path: `/api/orders/${orderId}/lines/${lineId}`, body: { accept_suggestion: true } },
    'Badlav',
  )

// ---------- Smart mode (GET / PUT /api/settings) ----------
// Basic mode runs on local models with no keys. Smart mode swaps in Sarvam and
// Gemini; a part whose key is missing is named in `message` and stays on basic.

async function settingsRequest(init?: RequestInit): Promise<ServerSettings> {
  const res = await apiFetch('/api/settings', { ...init, headers: { 'content-type': 'application/json' } })
  if (!res.ok) throw new Error(`Settings: ${res.status}`)
  return res.json() as Promise<ServerSettings>
}

export const getSettings = () => settingsRequest()

export const setSmartMode = (smart_mode: boolean) =>
  settingsRequest({ method: 'PUT', body: JSON.stringify({ smart_mode }) })

// ---------- Counter setup: shop, operator voice, menu ----------

async function json<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await apiFetch(path, init)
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