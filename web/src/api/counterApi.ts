import { useCounterStore } from '../state/store'
import type { Order } from '../types/contract'

// Operator actions. Each one is "ask the server; the server answers with
// order.updated over the socket". In demo mode we play the server's part locally.
//
// If the server is live but hasn't built that endpoint yet (404 / 405 / 501),
// we also do it locally, so Confirm and Paid never get stuck during the hackathon.

type Outcome = 'done' | 'not-built' | 'failed'
const NOT_BUILT = [404, 405, 501]

async function post(path: string): Promise<Outcome> {
  try {
    const res = await fetch(path, { method: 'POST' })
    if (res.ok) return 'done'
    if (NOT_BUILT.includes(res.status)) return 'not-built'
    return 'failed'
  } catch {
    return 'failed' // server unreachable
  }
}

// Locally: pretend the server changed the status and sent the full order back.
function setStatusLocally(order: Order, status: Order['status']) {
  useCounterStore.getState().applyEvent({
    type: 'order.updated',
    order: { ...order, status, updated_at: new Date().toISOString() },
  })
}

async function changeStatus(orderId: string, status: 'confirmed' | 'paid', path: string, label: string) {
  const { orders, source, applyEvent } = useCounterStore.getState()
  const order = orders[orderId]
  if (!order) return false

  if (source !== 'live') {
    setStatusLocally(order, status)
    return true
  }

  const outcome = await post(path)
  if (outcome === 'done') return true // the server's order.updated moves the slip
  if (outcome === 'not-built') {
    console.warn(`${path} not on the server yet; doing it on this screen only`)
    setStatusLocally(order, status)
    return true
  }
  applyEvent({ type: 'error', message: `${label} nahi hua. Dobara dabayein.` })
  return false
}

// Confirm locks the order (contract: POST /orders/{id}/confirm).
export const confirmOrder = (orderId: string) =>
  changeStatus(orderId, 'confirmed', `/orders/${orderId}/confirm`, 'Confirm')

// Paid closes it (contract: POST /orders/{id}/paid).
export const markPaid = (orderId: string) =>
  changeStatus(orderId, 'paid', `/orders/${orderId}/paid`, 'Paid')
