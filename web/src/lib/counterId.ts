// Which counter this browser is. On the online preview the server gives every
// id its own slips, menu, operator voice, UPI ID and records, so visitors never
// see or change each other's counter. A shop's own server ignores the id.
//
// Made once and kept in localStorage, so a reload returns to the same slips.

const KEY = 'ordersuno.counter'
let cached: string | null = null

function makeId() {
  if (typeof crypto !== 'undefined' && 'randomUUID' in crypto) return crypto.randomUUID()
  return `c-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`
}

export function counterId(): string {
  if (cached) return cached
  try {
    cached = localStorage.getItem(KEY)
    if (!cached) {
      cached = makeId()
      localStorage.setItem(KEY, cached)
    }
  } catch {
    cached = makeId() // private window or storage blocked: a fresh counter per visit
  }
  return cached
}

// Every REST call carries the id; the socket sends it as ?counter=…
export const counterHeaders = (): Record<string, string> => ({ 'x-counter-id': counterId() })
