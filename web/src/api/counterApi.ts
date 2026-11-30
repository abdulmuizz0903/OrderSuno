import { useCounterStore } from '../state/store'

// Operator actions. Each one is "ask the server; the server answers with
// order.updated over the socket". In demo mode we play the server's part locally.

// Returns true if the confirm went through, so the slip can un-tear if it didn't.
export async function confirmOrder(orderId: string): Promise<boolean> {
  const { orders, applyEvent, source } = useCounterStore.getState()
  const order = orders[orderId]
  if (!order) return false

  if (source === 'live') {
    // Contract: POST /orders/{id}/confirm locks the order and returns the read-back
    // text. The confirmed order itself arrives as order.updated on the socket.
    try {
      const res = await fetch(`/orders/${orderId}/confirm`, { method: 'POST' })
      if (res.ok) return true
      applyEvent({ type: 'error', message: `Confirm nahi hua (${res.status}). Dobara dabayein.` })
    } catch {
      applyEvent({ type: 'error', message: 'Confirm nahi hua: server tak nahi pahuncha. Dobara dabayein.' })
    }
    return false
  }

  // Demo: pretend the server confirmed it and sent the full order back.
  applyEvent({
    type: 'order.updated',
    order: { ...order, status: 'confirmed', updated_at: new Date().toISOString() },
  })
  return true
}
