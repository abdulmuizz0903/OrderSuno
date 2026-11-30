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
  keepOrder: (orderId: string) => void // "Customer chala gaya?" → Keep
  reset: () => void
}

// connecting: first try. live: the real server. demo: couldn't connect, mock is playing.
// reconnecting: was live, the connection dropped; slips stay, retrying.
export type Source = 'connecting' | 'live' | 'demo' | 'reconnecting'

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

  // The one door every server event walks through: mock, live socket or replay.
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
  setPaused: (paused) => set({ paused }), // step 4 also sends { type: 'pause' } to the server
  setMic: (mic) => set({ mic }),
  setMicLevel: (micLevel) => set({ micLevel }),
  setSource: (source) => set({ source }),
  openBill: (billOrderId) => set({ billOrderId }),
  closeBill: () => set({ billOrderId: null }),
  clearError: () => set({ lastError: null }),
  setHisaabOpen: (hisaabOpen) => set({ hisaabOpen }),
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
      const justArrived = mine.length === 0 // new speaker, no order yet
      if (order || writing || justArrived) {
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
