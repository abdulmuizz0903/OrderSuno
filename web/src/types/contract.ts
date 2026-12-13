// Mirrors ../docs/contract.md exactly. snake_case on purpose: these are
// the server's field names, so we never translate them.

export type ClipColor = 'marigold' | 'parrot' | 'rani' | 'peacock'

export type OrderStatus = 'live' | 'confirmed' | 'paid' | 'discarded'

export type Unit = 'piece' | 'cup' | 'plate' | 'kg' | 'gram' | 'packet'

// Modifiers for only some units: "teen chai, ek mein cheeni kam"
// → { count: 1, modifiers: ['cheeni kam'] }
export interface PerUnitModifier {
  count: number
  modifiers: string[]
}

export interface OrderLine {
  id: string
  menu_item_id: string | null // null when not on the menu
  name: string // display name from the menu; heard_as if not on menu
  unit: Unit
  heard_as: string
  quantity: number
  modifiers: string[]
  per_unit_modifiers: PerUnitModifier[]
  line_total: number
  confidence: number
  needs_review: boolean
  suggestion: string | null
  // Said in another language or word ("காபி" for Coffee) and matched to this
  // item; heard_as has the customer's own word. Older servers don't send it.
  translated?: boolean
}

// The customer's language, from the transcript's script; english when it has none.
export type Language =
  | 'hindi'
  | 'bengali'
  | 'marathi'
  | 'tamil'
  | 'telugu'
  | 'kannada'
  | 'malayalam'
  | 'gujarati'
  | 'punjabi'
  | 'odia'
  | 'assamese'
  | 'urdu'
  | 'english'

export interface Order {
  id: string
  customer_id: string // C1, C2...
  color: ClipColor
  lines: OrderLine[]
  total: number
  status: OrderStatus
  language: Language
  heard: string[]
  updated_at: string // ISO 8601
}

export interface LatencyStages {
  vad: number
  diar: number
  asr: number
  llm: number
}

// Every message the server can send. The `type` field tells TypeScript
// which shape the rest of the message has (a "discriminated union").
export type ServerEvent =
  | { type: 'speaker.new'; customer_id: string; color: ClipColor }
  | {
      type: 'transcript.partial'
      customer_id: string
      turn_id: string
      text: string
      language: Language
    }
  | { type: 'order.updated'; order: Order }
  | { type: 'operator.line'; text: string }
  | { type: 'noise.high' }
  | { type: 'noise.ok' }
  | { type: 'order.stale'; order_id: string }
  | { type: 'latency'; stages: LatencyStages }
  | { type: 'error'; message: string }

// JSON messages we send. Audio goes as binary frames, not JSON.
export type ClientMessage = { type: 'pause' } | { type: 'resume' }
