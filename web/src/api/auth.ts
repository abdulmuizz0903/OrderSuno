import { counterHeaders } from '../lib/counterId'
import { useAuthStore, type Role, type User } from '../state/auth'
import type { Order } from '../types/contract'

// Every request to /api goes through here. The login cookie rides along on its
// own (same origin); a 401 means the login ended (logged out elsewhere, password
// changed, expired), so the screen goes back to the login page.
export async function apiFetch(path: string, init?: RequestInit): Promise<Response> {
  // The counter id rides along on every call (only the online preview uses it).
  const headers = { ...counterHeaders(), ...(init?.headers as Record<string, string> | undefined) }
  const res = await fetch(path, { credentials: 'same-origin', ...init, headers })
  if (res.status === 401 && !path.startsWith('/api/auth/')) {
    const { phase, loggedOut } = useAuthStore.getState()
    if (phase === 'in' || phase === 'open') loggedOut()
  }
  return res
}

async function reason(res: Response): Promise<string> {
  const body = await res.json().catch(() => ({}))
  const detail = Array.isArray(body.detail)
    ? body.detail.map((d: { msg: string }) => d.msg).join(', ')
    : body.detail
  return String(detail ?? `${res.status} ${res.statusText}`).replace(/^Value error, /, '')
}

async function send<T>(path: string, method: string, body?: unknown): Promise<T> {
  const res = await apiFetch(path, {
    method,
    headers: body === undefined ? undefined : { 'content-type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!res.ok) throw new Error(await reason(res))
  return res.json() as Promise<T>
}

// ---------- Login ----------

// On page load. A server without /api/auth (the fake server) or one that is down
// shows the counter as before; the socket and any later 401 take it from there.
export async function checkAuth() {
  const store = useAuthStore.getState()
  try {
    const res = await fetch('/api/auth/status', { credentials: 'same-origin', headers: counterHeaders() })
    const type = res.headers.get('content-type') ?? ''
    if (!res.ok || !type.includes('json')) return store.setOpen()
    store.setStatus(await res.json())
  } catch {
    store.setOpen()
  }
}

export async function logIn(username: string, password: string) {
  const { user } = await send<{ user: User }>('/api/auth/login', 'POST', { username, password })
  useAuthStore.getState().loggedIn(user)
  await checkAuth() // picks up whether this owner should see the welcome flow
}

export async function makeOwner(username: string, password: string) {
  const { user } = await send<{ user: User }>('/api/auth/setup', 'POST', { username, password, role: 'owner' })
  useAuthStore.getState().loggedIn(user)
  await checkAuth() // a brand-new shop: the welcome flow comes next
}

export async function logOut() {
  await fetch('/api/auth/logout', { method: 'POST', credentials: 'same-origin', headers: counterHeaders() }).catch(() => undefined)
  useAuthStore.getState().loggedOut()
}

export const changePassword = (current_password: string, new_password: string) =>
  send<{ user: User }>('/api/auth/password', 'PUT', { current_password, new_password })

// ---------- Staff accounts (owner only) ----------

export const listUsers = () => send<User[]>('/api/users', 'GET')

export const createUser = (username: string, password: string, role: Role) =>
  send<User>('/api/users', 'POST', { username, password, role })

export const deleteUser = (id: number) => send<{ ok: boolean }>(`/api/users/${id}`, 'DELETE')

export const resetUserPassword = (id: number, password: string) =>
  send<{ ok: boolean }>(`/api/users/${id}/password`, 'PUT', { password })

// ---------- Records ----------

export interface OrderRecord {
  uid: string
  order: Order
  edited: boolean
  created_at: string
  confirmed_at: string | null
  paid_at: string | null
  discarded_at: string | null
  events: { at: string; status: Order['status']; total: number; by: string | null }[]
}

export interface DaySummary {
  date: string
  total_sales: number
  order_count: number
  average_order?: number
  items:{ name: string; unit: Order['lines'][number]['unit']; quantity: number; sales: number }[]
}

export const getOrderHistory = (date?: string, limit?: number) => {
  const q = new URLSearchParams()
  if (date) q.set('date', date)
  if (limit) q.set('limit', String(limit))
  return send<OrderRecord[]>(`/api/orders/history${q.size ? `?${q}` : ''}`, 'GET')
}

// One line per day in the book (GET /api/hisaab/days), newest first.
export interface DayRow {
  date: string
  orders: number
  paid: number
  sales: number
  discarded: number
  open: number
}

export const getHisaabDays = (limit = 365) => send<DayRow[]>(`/api/hisaab/days?limit=${limit}`, 'GET')

export const getHisaab = (date?: string) => send<DaySummary>(`/api/hisaab${date ? `?date=${date}` : ''}`, 'GET')
