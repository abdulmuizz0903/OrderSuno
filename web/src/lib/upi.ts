import type { Order } from '../types/contract'

// Your UPI ID and shop name come from web/.env.local (never committed):
//   VITE_UPI_VPA=yourshop@okaxis
//   VITE_SHOP_NAME=Sharma Chai Corner
export const upiId: string | undefined = import.meta.env.VITE_UPI_VPA?.trim() || undefined
export const shopName: string = import.meta.env.VITE_SHOP_NAME || 'OrderSuno'

// What the QR on the bill holds.
//   With a UPI ID:  upi://pay?pa=<UPI ID>&pn=<shop>&am=<exact amount>&cu=INR&tn=<note>
//                   Any UPI app that scans it opens with the shop and amount filled in.
//   Without one:    a demo QR. It looks the same on screen but only holds text,
//                   so scanning it can never send money to anyone.
export function billQr(order: Order): { content: string; isDemo: boolean } {
  const amount = order.total.toFixed(2) // UPI apps expect 2 decimals: 90.00
  const note = `Order ${order.id.replace(/\D/g, '')}`

  if (!upiId) {
    return { content: `OrderSuno demo bill. ${note}. Rs ${amount}`, isDemo: true }
  }
  const params = [
    // A UPI ID is only letters, digits, . - _ and @. Keep the @ as-is:
    // some UPI apps don't decode %40 and reject the ID.
    `pa=${upiId}`,
    `pn=${encodeURIComponent(shopName)}`,
    `am=${amount}`,
    'cu=INR',
    `tn=${encodeURIComponent(note)}`,
  ]
  return { content: `upi://pay?${params.join('&')}`, isDemo: false }
}
