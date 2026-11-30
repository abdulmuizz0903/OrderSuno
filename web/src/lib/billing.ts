import { confirmOrder, markPaid } from '../api/counterApi'
import { useCounterStore } from '../state/store'

// Confirm → the bill sheet opens straight away. No spoken read-back.
export async function confirmAndBill(orderId: string) {
  if (await confirmOrder(orderId)) useCounterStore.getState().openBill(orderId)
}

// ---------- Paid → tear the slip off the rail ----------
// The tear animation lives in the Slip, but Paid is pressed in the bill sheet.
// Each slip registers its tear here, so the sheet can ask for it by order id.

type Tear = () => Promise<void>
const tears = new Map<string, Tear>()

export function registerTear(orderId: string, tear: Tear) {
  tears.set(orderId, tear)
  return () => {
    if (tears.get(orderId) === tear) tears.delete(orderId)
  }
}

export async function payAndTear(orderId: string) {
  useCounterStore.getState().closeBill()
  await new Promise((r) => setTimeout(r, 250)) // let the sheet slide away first
  const tear = tears.get(orderId)
  if (tear) await tear() // tears, then calls markPaid itself
  else await markPaid(orderId) // slip not on screen (scrolled away): just mark it paid
}
