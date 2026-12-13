import { useMemo } from 'react'
import { create } from 'zustand'
import type {
  ClipColor,
  LatencyStages,
  Order,
  ServerEvent,
} from '../types/contract'

export type Connection = 'idle' | 'connecting' | 'open' | 'closed'

// What the customer is saying right now, before the order prints.
export interface Handwriting {
  turnId: string
  text: string
}

interface CounterState {
  orders: Record<string, Order> // by order id; discarded ones stay, just hidden
  speakers: Record<string, ClipColor> // by customer id
  handwriting: Record<string, Handwriting> // by customer id
  operatorLine: string | null
  noiseHigh: boolean
  staleOrderIds: string[]
  latency: LatencyStages | null
  lastError: string | null
  connection: Connection
  paused: boolean // app state, not from the server
  billOrderId: string | null
  hisaabOpen: boolean
  mic: MicState // the device, not the order data: reset() leaves it alone
  micLevel: number // 0..1, about 25 updates a second
  source: Source // where events come from; reset() leaves it alone too
  setup: SetupTab | null // which Setup tab is open, null = closed
  shop: Shop | null // UPI ID and shop name from the server, for the bill's QR
  operatorEnrolled: boolean | null // null = not known yet
  serverSettings: ServerSettings | null // basic or smart mode, from the server

  applyEvent: (event: ServerEvent) => void
  setConnection: (connection: Connection) => void
  setPaused: (paused: boolean) => void
  setMic: (mic: MicState) => void
  setMicLevel: (level: number) => void
  setSource: (source: Source) => void
  openBill: (orderId: string) => void
  closeBill: () => void
  clearError: () => void
  setHisaabOpen: (open: boolean) => void
  openSetup: (tab: SetupTab) => void
  closeSetup: () => void
  setShop: (shop: Shop) => void
  setOperatorEnrolled: (enrolled: boolean) => void
  setServerSettings: (settings: ServerSettings | null) => void
  keepOrder: (orderId: string) => void // "Customer chala gaya?" → Keep
  reset: () => void
}

// connecting: first try. live: the real server. offline: never reached it, retrying.
// reconnecting: was live, the connection dropped; slips stay, retrying.
export type Source = 'connecting' | 'live' | 'offline' | 'reconnecting'

export type SetupTab = 'voice' | 'menu' | 'upi' | 'smart' | 'account' | 'language'

// GET /api/settings
export interface ServerSettings {
  smart_mode: boolean
  missing_keys: string[]
  message: string | null // e.g. "Smart mode: GEMINI_API_KEY not set"
  components: Record<string, { active: string; smart: boolean; missing_key: string | null }>
  // What reads orders right now, e.g. { backend: 'local', label: 'Gemma (local)' } or { backend: 'rules', label: 'Rules' }
  reducer?: { backend: 'local' | 'gemini' | 'rules'; label: string }
}

export interface Shop {
  upi_vpa: string // empty = no UPI ID yet, the bill shows a demo QR
  shop_name: string
}

export type MicState = 'off' | 'starting' | 'on' | 'denied' | 'failed'

const empty = {
  orders: {},
  speakers: {},
  handwriting: {},
  operatorLine: null,
  noiseHigh: false,
  staleOrderIds: [],
  latency: null,
  lastError: null,
  connection: 'idle' as Connection,
  paused: false,
  billOrderId: null as string | null, // the order whose bill sheet is open
  hisaabOpen: false,
}

export const useCounterStore = create<CounterState>()((set) => ({
  ...empty,
  mic: 'off',
  micLevel: 0,
  source: 'connecting',
  setup: null,
  shop: null,
  operatorEnrolled: null,
  serverSettings: null,

  // The one door every server event walks through.
  applyEvent: (event) =>
    set((s) => {
      switch (event.type) {
        case 'speaker.new':
          return { speakers: { ...s.speakers, [event.customer_id]: event.color } }

        case 'transcript.partial':
          // Same turn_id replaces the text; a new turn_id starts fresh handwriting.
          return {
            handwriting: {
              ...s.handwriting,
              [event.customer_id]: { turnId: event.turn_id, text: event.text },
            },
          }

        case 'order.updated': {
          const { order } = event
          // The reducer answered, so the scribble becomes print: drop the handwriting.
          const handwriting = { ...s.handwriting }
          delete handwriting[order.customer_id]
          return {
            orders: { ...s.orders, [order.id]: order },
            handwriting,
            staleOrderIds: s.staleOrderIds.filter((id) => id !== order.id),
          }
        }

        case 'operator.line':
          return { operatorLine: event.text }

        case 'noise.high':
          return { noiseHigh: true }

        case 'noise.ok':
          return { noiseHigh: false }

        case 'order.stale':
          return s.staleOrderIds.includes(event.order_id)
            ? {}
            : { staleOrderIds: [...s.staleOrderIds, event.order_id] }

        case 'latency':
          return { latency: event.stages }

        case 'error':
          return { lastError: event.message }
      }
    }),

  setConnection: (connection) => set({ connection }),
  setPaused: (paused) => set({ paused }), // the socket also tells the server
  setMic: (mic) => set({ mic }),
  setMicLevel: (micLevel) => set({ micLevel }),
  setSource: (source) => set({ source }),
  openBill: (billOrderId) => set({ billOrderId }),
  closeBill: () => set({ billOrderId: null }),
  clearError: () => set({ lastError: null }),
  setHisaabOpen: (hisaabOpen) => set({ hisaabOpen }),
  openSetup: (setup) => set({ setup }),
  closeSetup: () => set({ setup: null }),
  setShop: (shop) => set({ shop }),
  setOperatorEnrolled: (operatorEnrolled) => set({ operatorEnrolled }),
  setServerSettings: (serverSettings) => set({ serverSettings }),
  keepOrder: (orderId) => set((s) => ({ staleOrderIds: s.staleOrderIds.filter((id) => id !== orderId) })),
  reset: () => set(empty),
}))

// ---------- Views: turn raw state into what the screen shows ----------

export interface RailSlip {
  customerId: string
  color: ClipColor
  order: Order | null // null while the customer is still talking
  handwriting: Handwriting | null
}

export const customerNumber = (id: string) => Number(id.replace(/\D/g, '')) || 0

// Slips hanging on the rail: anyone talking now, or with an order not yet paid.
// Our display rule (tell the backend): live and confirmed stay on the rail,
// only paid goes to the spike. The WebSocket messages don't change.
export function useRailSlips(): RailSlip[] {
  // Pick each raw piece separately so this re-renders only when one changes...
  const orders = useCounterStore((s) => s.orders)
  const speakers = useCounterStore((s) => s.speakers)
  const handwriting = useCounterStore((s) => s.handwriting)

  // ...then build the new array once per change. Building it inside the
  // selector would make a new array every render and loop forever.
  return useMemo(() => {
    const all = Object.values(orders)
    const slips: RailSlip[] = []
    for (const [customerId, color] of Object.entries(speakers)) {
      const mine = all.filter((o) => o.customer_id === customerId)
      const order =
        mine.find((o) => o.status === 'live') ?? mine.find((o) => o.status === 'confirmed') ?? null
      const writing = handwriting[customerId] ?? null
      // A slip needs something on it: words being written, or at least one item.
      // Not shown: a voice that said nothing orderable ("hello", a cough Whisper
      // heard as "Thank you"), or a customer whose only slip was discarded.
      const hasItems = (order?.lines.length ?? 0) > 0
      if (writing || hasItems) {
        slips.push({ customerId, color, order, handwriting: writing })
      }
    }
    return slips.sort((a, b) => customerNumber(a.customerId) - customerNumber(b.customerId))
  }, [orders, speakers, handwriting])
}

// Bills stabbed on the spike: paid, newest on top.
export function useSpikeOrders(): Order[] {
  const orders = useCounterStore((s) => s.orders)
  return useMemo(
    () =>
      Object.values(orders)
        .filter((o) => o.status === 'paid')
        .sort((a, b) => b.updated_at.localeCompare(a.updated_at)),
    [orders],
  )
}