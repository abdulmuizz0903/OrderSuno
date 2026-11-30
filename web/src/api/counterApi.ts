import { useCounterStore } from '../state/store'

// Operator actions. Each one is "ask the server, the server answers with
// order.updated". For now the mock answers locally; step 4 swaps in the real
// call (POST /orders/{id}/confirm) and nothing else in the app changes.

export async function confirmOrder(orderId: string) {
  const { orders, applyEvent } = useCounterStore.getState()
  const order = orders[orderId]
  if (!order) return

  // Mock: pretend the server confirmed it and sent the full order back.
  applyEvent({
    type: 'order.updated',
    order: { ...order, status: 'confirmed', updated_at: new Date().toISOString() },
  })
}
