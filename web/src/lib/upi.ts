import { useCounterStore, type Shop } from '../state/store'
import type { Order } from '../types/contract'

// The UPI ID and shop name are set in Setup → UPI and saved on the server.
// Without a server value, the build-time ones from web/.env.local are used:
//   VITE_UPI_VPA=yourshop@okaxis
//   VITE_SHOP_NAME=Sharma Chai Corner
const fallbackUpi: string | undefined = import.meta.env.VITE_UPI_VPA?.trim() || undefined
const fallbackName: string = import.meta.env.VITE_SHOP_NAME || 'OrderSuno'

export function shopDetails(shop: Shop | null): { upiId: string | undefined; shopName: string } {
  return {
    upiId: shop ? shop.upi_vpa || undefined : fallbackUpi,
    shopName: shop?.shop_name || fallbackName,
  }
}

// For components: re-renders when the operator changes the UPI ID in Setup.
export function useShopDetails() {
  return shopDetails(useCounterStore((s) => s.shop))
}

// What the QR on the bill holds.
//   With a UPI ID:  upi://pay?pa=<UPI ID>&pn=<shop>&am=<exact amount>&cu=INR&tn=<note>
//                   Any UPI app that scans it opens with the shop and amount filled in.
//   Without one:    a demo QR. It looks the same on screen but only holds text,
//                   so scanning it can never send money to anyone.
export function billQr(order: Order, shop: Shop | null): { content: string; isDemo: boolean } {
  const { upiId, shopName } = shopDetails(shop)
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
