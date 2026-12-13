import type { ClipColor, Order, OrderLine, ServerEvent, Unit } from '../types/contract'

// One event, and when it fires (ms after the script starts).
export interface ScriptedEvent {
  at: number
  event: ServerEvent
}

// Small builders so the story below stays readable.
function line(
  id: string,
  menu_item_id: string | null,
  name: string,
  unit: Unit,
  heard_as: string,
  quantity: number,
  line_total: number,
  extra: Partial<OrderLine> = {},
): OrderLine {
  return {
    id,
    menu_item_id,
    name,
    unit,
    heard_as,
    quantity,
    modifiers: [],
    per_unit_modifiers: [],
    line_total,
    confidence: 0.93,
    needs_review: false,
    suggestion: null,
    ...extra,
  }
}

function order(
  id: string,
  customer_id: string,
  color: ClipColor,
  lines: OrderLine[],
  heard: string[],
  status: Order['status'] = 'live',
): ServerEvent {
  return {
    type: 'order.updated',
    order: {
      id,
      customer_id,
      color,
      lines,
      total: lines.reduce((sum, l) => sum + l.line_total, 0),
      status,
      language: 'english',
      heard,
      updated_at: new Date().toISOString(),
    },
  }
}

// The demo story: two customers talk over each other, one changes their
// mind, the operator asks a question, a third customer has an unclear item.
const chaiKadak = (qty: number, extra: Partial<OrderLine> = {}) =>
  line('l1', 'chai', 'Chai', 'cup', 'kadak chai', qty, qty * 20, { modifiers: ['kadak'], ...extra })
const bunMaska = line('l2', 'bun-maska', 'Bun maska', 'piece', 'bun maska', 1, 30)
const maggi = (modifiers: string[]) =>
  line('l1', 'maggi', 'Maggi', 'plate', 'maggi', 1, 60, { modifiers })
// "teen chai, ek mein cheeni kam" → 3 Chai (1 cheeni kam)
const threeChai = chaiKadak(3, { per_unit_modifiers: [{ count: 1, modifiers: ['cheeni kam'] }] })
const c1Heard = ['do kadak chai aur ek bun maska', 'nahi nahi, teen chai kar do, ek mein cheeni kam']

export const demoScript: ScriptedEvent[] = [
  { at: 500, event: { type: 'speaker.new', customer_id: 'C1', color: 'marigold' } },
  { at: 1000, event: { type: 'transcript.partial', customer_id: 'C1', turn_id: 't1', text: 'do kadak chai', language: 'english' } },
  { at: 1800, event: { type: 'transcript.partial', customer_id: 'C1', turn_id: 't1', text: 'do kadak chai aur ek bun maska', language: 'english' } },

  { at: 2200, event: { type: 'speaker.new', customer_id: 'C2', color: 'parrot' } },
  { at: 2800, event: { type: 'transcript.partial', customer_id: 'C2', turn_id: 't2', text: 'bhaiya ek maggi', language: 'english' } },
  { at: 3600, event: { type: 'transcript.partial', customer_id: 'C2', turn_id: 't2', text: 'bhaiya ek maggi extra cheese', language: 'english' } },

  { at: 4000, event: order('o1', 'C1', 'marigold', [chaiKadak(2), bunMaska], ['do kadak chai aur ek bun maska']) },
  { at: 5200, event: { type: 'operator.line', text: 'Maggi spicy chalega?' } },
  { at: 5600, event: order('o2', 'C2', 'parrot', [maggi(['extra cheese'])], ['bhaiya ek maggi extra cheese']) },

  { at: 6400, event: { type: 'transcript.partial', customer_id: 'C2', turn_id: 't3', text: 'haan, par kam spicy', language: 'english' } },
  { at: 7600, event: order('o2', 'C2', 'parrot', [maggi(['extra cheese', 'kam spicy'])], ['bhaiya ek maggi extra cheese', 'haan, par kam spicy']) },
  { at: 7700, event: { type: 'latency', stages: { vad: 28, diar: 470, asr: 760, llm: 880 } } },

  // Change of mind: C1 goes from 2 chai to 3, one with less sugar.
  // Same order id, so the slip updates instead of duplicating.
  { at: 9000, event: { type: 'transcript.partial', customer_id: 'C1', turn_id: 't4', text: 'nahi nahi, teen chai kar do', language: 'english' } },
  { at: 9600, event: { type: 'transcript.partial', customer_id: 'C1', turn_id: 't4', text: 'nahi nahi, teen chai kar do, ek mein cheeni kam', language: 'english' } },
  { at: 10600, event: order('o1', 'C1', 'marigold', [threeChai, bunMaska], c1Heard) },

  // Unclear item: "somosa" is flagged with a suggestion.
  { at: 11000, event: { type: 'speaker.new', customer_id: 'C3', color: 'rani' } },
  { at: 11500, event: { type: 'transcript.partial', customer_id: 'C3', turn_id: 't5', text: 'aadha kilo cheeni', language: 'english' } },
  { at: 12300, event: { type: 'transcript.partial', customer_id: 'C3', turn_id: 't5', text: 'aadha kilo cheeni aur do somosa', language: 'english' } },
  {
    at: 13400,
    event: order('o3', 'C3', 'rani', [
      line('l1', 'sugar', 'Sugar', 'kg', 'aadha kilo cheeni', 0.5, 25),
      // Not matched to the menu, so it costs nothing until the operator taps "Samosa?".
      line('l2', null, 'somosa', 'piece', 'somosa', 2, 0, { confidence: 0.58, needs_review: true, suggestion: 'Samosa' }),
    ], ['aadha kilo cheeni aur do somosa']),
  },
  { at: 13500, event: { type: 'latency', stages: { vad: 31, diar: 512, asr: 804, llm: 910 } } },

  { at: 15000, event: { type: 'noise.high' } },

  // Rush hour: four more customers, to see the rail with seven slips.
  // Only 4 clip colours exist in the contract, so C5 reuses marigold, C6 parrot, C7 rani.
  { at: 14000, event: { type: 'speaker.new', customer_id: 'C4', color: 'peacock' } },
  { at: 14400, event: { type: 'transcript.partial', customer_id: 'C4', turn_id: 't6', text: 'ek cutting chai aur do samose', language: 'english' } },
  { at: 15600, event: order('o4', 'C4', 'peacock', [
    line('l1', 'chai', 'Chai', 'cup', 'cutting chai', 1, 20, { modifiers: ['cutting'] }),
    line('l2', 'samosa', 'Samosa', 'piece', 'samose', 2, 30),
  ], ['ek cutting chai aur do samose']) },

  { at: 15000, event: { type: 'speaker.new', customer_id: 'C5', color: 'marigold' } },
  { at: 15400, event: { type: 'transcript.partial', customer_id: 'C5', turn_id: 't7', text: 'do Parle-G aur ek chai', language: 'english' } },
  { at: 16800, event: order('o5', 'C5', 'marigold', [
    line('l1', 'parle-g', 'Parle-G', 'packet', 'parle-g', 2, 20),
    line('l2', 'chai', 'Chai', 'cup', 'chai', 1, 20),
  ], ['do Parle-G aur ek chai']) },

  { at: 16200, event: { type: 'speaker.new', customer_id: 'C6', color: 'parrot' } },
  { at: 16600, event: { type: 'transcript.partial', customer_id: 'C6', turn_id: 't8', text: 'ek bun maska aur ek chai', language: 'english' } },
  { at: 17800, event: order('o6', 'C6', 'parrot', [
    line('l1', 'bun-maska', 'Bun maska', 'piece', 'bun maska', 1, 30),
    line('l2', 'chai', 'Chai', 'cup', 'chai', 1, 20),
  ], ['ek bun maska aur ek chai']) },

  { at: 17400, event: { type: 'speaker.new', customer_id: 'C7', color: 'rani' } },
  { at: 17800, event: { type: 'transcript.partial', customer_id: 'C7', turn_id: 't9', text: 'ek maggi double masala', language: 'english' } },
  { at: 19200, event: order('o7', 'C7', 'rani', [
    line('l1', 'maggi', 'Maggi', 'plate', 'maggi', 1, 60, { modifiers: ['double masala'] }),
  ], ['ek maggi double masala']) },

  // No scripted confirm: pressing Confirm on a slip is what sends it to the spike.
  { at: 18000, event: { type: 'noise.ok' } },

  { at: 19000, event: { type: 'order.stale', order_id: 'o2' } },
]
