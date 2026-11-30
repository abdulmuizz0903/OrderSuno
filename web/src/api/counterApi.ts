import { useCounterStore } from '../state/store'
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
