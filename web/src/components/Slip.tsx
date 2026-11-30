import { motion, useAnimate } from 'framer-motion'
import { useEffect, useState } from 'react'
import { acceptSuggestion, discardOrder, markPaid, removeLine, setQuantity } from '../api/counterApi'
import { confirmAndBill, registerTear } from '../lib/billing'
import { useState } from 'react'
import { acceptSuggestion, confirmOrder } from '../api/counterApi'
import { formatDetails, formatQuantity, formatRupees } from '../lib/format'
import { hangFor } from '../lib/hang'
import { useCounterStore, type RailSlip } from '../state/store'
import type { ClipColor, Order, OrderLine } from '../types/contract'
import { Scribble } from './Scribble'


// Full class names (Tailwind can't see classes built from strings).
// Label colour picked per clip so "C1" passes contrast at 22px bold.
const clipColor: Record<ClipColor, string> = {
  marigold: 'bg-marigold text-ink',
  parrot: 'bg-parrot text-white',
  rani: 'bg-rani text-white',
  peacock: 'bg-peacock text-white',
}

// A bulldog clip: steel spring roll on top, painted jaw with the customer label.
function Clip({ color, label }: { color: ClipColor; label: string }) {
  return (
    <div className="relative z-30 -mt-7 flex flex-col items-center">
      <span
        aria-hidden="true"
        className="relative z-10 h-3.5 w-[4.5rem] rounded-full border border-ink/60 bg-linear-to-b from-white/70 via-steel-deep to-steel-dark"
      />
      <span
        className={[
          '-mt-1.5 flex h-10 w-16 items-center justify-center rounded-b-md',
          'bg-linear-to-b from-white/35 via-transparent to-black/25',
          'border-2 border-ink/70 text-title font-bold',
          clipColor[color],
        ].join(' ')}
      >
        {label}
      </span>
    </div>
  )
}

// The one-tap fix on a flagged line: tap "Samosa?" and the line becomes Samosa.
function FlagChip({ orderId, line }: { orderId: string; line: OrderLine }) {
// The one-tap fix on a flagged line.
function FlagChip({ line, orderId }: { line: OrderLine; orderId: string }) {
  if (!line.suggestion) {
    return <span className="block font-medium">Menu mein nahi</span>
  }
  return (
    <button
      type="button"
      onClick={() => acceptSuggestion(orderId, line.id)}
      aria-label={`Accept ${line.suggestion}`}
      onClick={() => void acceptSuggestion(orderId, line.id)}
      className="mt-1 min-h-12 rounded-full border-2 border-chili bg-white/60 px-4 font-semibold text-chili"
    >
      {line.suggestion}?
    </button>
  )
}

// Weights change by half a kilo (or 50 g); everything else by one.
const stepFor = (line: OrderLine) => (line.unit === 'kg' ? 0.5 : line.unit === 'gram' ? 50 : 1)

// A line in edit mode: name on top, then − quantity + and a remove button.
// Two rows, because three 48px buttons and a name don't fit side by side on a slip.
function EditLine({ orderId, line }: { orderId: string; line: OrderLine }) {
  const step = stepFor(line)
  const square = 'flex size-12 items-center justify-center border-2 border-ink text-title font-bold'
  return (
    <li className="col-span-3 border-b border-dashed border-ink/30 pb-2">
      <p className={`text-title font-bold ${line.needs_review ? 'text-chili' : ''}`}>{line.name}</p>
      <div className="mt-1 flex items-center gap-2">
        <button
          type="button"
          aria-label={`${line.name} kam karo`}
          disabled={line.quantity <= step} // to remove the line, use ✕
          onClick={() => setQuantity(orderId, line.id, line.quantity - step)}
          className={`${square} disabled:border-ink/25 disabled:text-ink/25`}
        >
          −
        </button>
        <span className="min-w-14 text-center text-title font-bold">{formatQuantity(line)}</span>
        <button
          type="button"
          aria-label={`${line.name} badhao`}
          onClick={() => setQuantity(orderId, line.id, line.quantity + step)}
          className={square}
        >
          +
        </button>
        <button
          type="button"
          aria-label={`${line.name} hatao`}
          onClick={() => removeLine(orderId, line.id)}
          className={`${square} ml-auto border-chili text-chili`}
        >
          ✕
        </button>
      </div>
    </li>
  )
}

// ---------- Print timing ----------
const SHRINK = 0.2 // s: handwriting shrinks into the heard line first
const STAMP = 0.15 // s: each line presses in
const GAP = 0.09 // s: between lines, like a printer feeding paper

// A rubber stamp: a touch too big and faint, then pressed flat and solid.
const stamp = {
  initial: { opacity: 0, scale: 1.04 },
  animate: { opacity: 1, scale: 1 },
}

// Everything that changes how a line reads. Different fingerprint = the line changed.
const fingerprint = (l: OrderLine) =>
  JSON.stringify([l.name, l.quantity, l.modifiers, l.per_unit_modifiers, l.line_total, l.needs_review])

// One printed row: quantity | name and details | price.
// It stamps in when it first appears; a changed line also gets a marker swipe.
function SlipLine({
  orderId,
  line,
  delay,
  changed,
}: {
  orderId: string
  line: OrderLine
  line,
  orderId,
  delay,
  changed,
}: {
  line: OrderLine
  orderId: string
  delay: number
  changed: boolean
}) {
  const details = formatDetails(line)
  return (
    // baseline: the small price sits on the same line as the big name
    <motion.li
      {...stamp}
      transition={{ duration: STAMP, delay, ease: 'easeOut' }}
      className={`relative col-span-3 grid grid-cols-subgrid items-baseline ${line.needs_review ? 'text-chili' : ''}`}
    >
      {changed && (
        // Highlighter: swipes left to right, holds, then fades over about a second.
        // multiply keeps the text on top readable.
        <motion.span
          aria-hidden="true"
          className="absolute -inset-x-2 inset-y-0 origin-left bg-marker mix-blend-multiply"
          initial={{ scaleX: 0, opacity: 1 }}
          animate={{ scaleX: [0, 1, 1], opacity: [1, 1, 0] }}
          transition={{ duration: 1.3, delay, times: [0, 0.2, 1] }}
        />
      )}
      {/* Quantity and name are what the kitchen needs at a glance: 22px bold */}
      <span className="text-right text-title font-bold">
        {line.needs_review && '? '}
        {formatQuantity(line)}
      </span>
      <span>
        <span className="text-title font-bold">{line.name}</span>
        {details && <span className="block text-steel-dark">{details}</span>}
        {line.needs_review && <FlagChip orderId={orderId} line={line} />}
        {line.needs_review && <FlagChip line={line} orderId={orderId} />}
      </span>
      <span className="text-right">{formatRupees(line.line_total)}</span>
    </motion.li>
  )
}

// Lines that are new or different since the last version of this order.
function changedLineIds(before: Order | null, after: Order | null): string[] {
  if (!before || !after) return [] // first print: nothing "changed", it's all new
  return after.lines
    .filter((line) => {
      const old = before.lines.find((l) => l.id === line.id)
      return !old || fingerprint(old) !== fingerprint(line)
    })
    .map((line) => line.id)
}

// offset: space before this slip (negative = overlap the one before it).
// stack: its place in the row; later slips hang in front of earlier ones.
// crowded: slips overlap, so keep a wider blank right margin that can be covered safely.
export function Slip({
  slip,
  offset,
  stack,
  crowded,
}: {
  slip: RailSlip
  offset: number
  stack: number
  crowded: boolean
}) {
  const { order, handwriting } = slip
  const serial = order?.id.replace(/\D/g, '')
  const hang = hangFor(slip.customerId)
  const openBill = useCounterStore((s) => s.openBill)

  // Compare with the previous version of the order to find what changed.
  const [previousOrder, setPreviousOrder] = useState(order)
  const [changedIds, setChangedIds] = useState<string[]>([])
  if (order !== previousOrder) {
    setChangedIds(changedLineIds(previousOrder, order))
    setPreviousOrder(order)
  }

  // Which lines print this time, in order: all of them on first print,
  // only the changed ones on an update. Unchanged lines don't move at all.
  const printing = changedIds.length > 0 ? changedIds : (order?.lines.map((l) => l.id) ?? [])
  const delayFor = (id: string) => SHRINK + Math.max(0, printing.indexOf(id)) * GAP
  const totalDelay = SHRINK + printing.length * GAP

  // ---------- Confirm: open the bill ----------
  const [confirming, setConfirming] = useState(false)
  async function confirm() {
    if (!order || confirming) return
    setConfirming(true)
    await confirmAndBill(order.id) // locks the order and opens the bill sheet
    setConfirming(false)
  }
  const confirmed = order?.status === 'confirmed'

  // ---------- Edit and discard ----------
  const [editingNow, setEditing] = useState(false)
  const editing = editingNow && order?.status === 'live' // only an unbilled slip can be edited
  const [askDiscard, setAskDiscard] = useState(false) // discard asks once: it can't be undone
  const stale = useCounterStore((s) => (order ? s.staleOrderIds.includes(order.id) : false))
  const keepOrder = useCounterStore((s) => s.keepOrder)

  // ---------- Paid: tear off, then fly to the spike ----------
  const [paper, animate] = useAnimate()
  const [tearing, setTearing] = useState(false)
  const pull = hang.tilt < 0 ? -1 : 1 // tear further the way it already leans

  async function tearOff() {
    if (!order || tearing) return
    setTearing(true) // also gives the paper its layoutId, so Framer can fly it
    // 1. the jerk: a quick tug up against the perforation
    await animate(paper.current, { y: hang.drop - 5, rotate: hang.tilt - pull * 1.5 }, { duration: 0.08 })
    // 2. it rips free: drops and twists
    await animate(paper.current, { y: hang.drop + 26, rotate: hang.tilt + pull * 7 }, { duration: 0.16, ease: 'easeIn' })
    // 3. paid: the order leaves the rail and joins the spike. Framer sees the
    //    same layoutId on the spike and flies the paper there.
    const ok = await markPaid(order.id)
    if (!ok) {
      // The server said no (or wasn't there): hang the slip back up, try again later.
      setTearing(false)
      await animate(paper.current, { y: hang.drop, rotate: hang.tilt }, { duration: 0.2 })
    }
  }

  // Paid is pressed in the bill sheet; let it find this slip's tear by order id.
  useEffect(() => (order ? registerTear(order.id, tearOff) : undefined))

  return (
    // layout="position": when a neighbour leaves, slide over smoothly (position only,
    // so a slip growing taller never gets squashed). exit: fade away the clip and all.
    <motion.article
      layout="position"
      exit={{ opacity: 0, transition: { duration: 0.3 } }}
      aria-label={`Slip ${slip.customerId}`}
      // z-index above the rail (z-20) so the clip still grips it
      style={{ marginLeft: offset, zIndex: 30 + stack }}
      className="relative flex w-72 shrink-0 flex-col items-center"
    >
      <Clip color={slip.color} label={slip.customerId} />

      {/* Wrapper swings from its top centre and carries the shadow.
          drop-shadow follows the masked shape; box-shadow would be cut off. */}
      <motion.div
        ref={paper}
        // Only while tearing: the spike's bill has the same layoutId, so it flies in from here
        layoutId={tearing && order ? `bill-${order.id}` : undefined}
        style={{
          x: hang.shift,
          y: hang.drop,
          rotate: hang.tilt,
          // swing from the point the clip holds, not from the paper's centre
          transformOrigin: `calc(50% - ${hang.shift}px) 0`,
        }}
        className="-mt-3 w-full drop-shadow-[3px_4px_0_var(--color-ink)]"
      >
        <div className={`perforated paper relative pt-7 pb-5 pl-5 ${crowded ? 'pr-10' : 'pr-5'}`}>
          {serial && <p className="text-right text-label text-chili">No. {serial}</p>}

          {confirmed && (
            // Rubber stamp in carbon ink: "the bill is made, waiting for payment"
            <motion.p
              initial={{ scale: 1.4, opacity: 0 }}
              animate={{ scale: 1, opacity: 0.85 }}
              transition={{ duration: 0.15 }}
              className="absolute top-12 right-6 z-10 -rotate-12 rounded-sm border-[3px] border-carbon px-2 text-title font-bold text-carbon"
            >
              Bill bana
            </motion.p>
          )}

          {/* Live handwriting while they speak; afterwards, the small heard record */}
          {handwriting ? (
            // key = turnId: a new turn starts fresh handwriting (contract rule)
            <Scribble key={handwriting.turnId} text={handwriting.text} />
          ) : order ? (
            // One quiet line once printed, so the eye goes to the print, not the scribble.
            // It starts at the handwriting's size (22/17 = 1.3x) in the same spot and
            // shrinks up to normal, so the big scribble seems to shrink into it.
            <motion.p
              initial={{ scale: 22 / 17, opacity: 0.6 }}
              animate={{ scale: 1, opacity: 1 }}
              transition={{ duration: SHRINK, ease: 'easeOut' }}
              className="font-hand line-clamp-1 origin-top-left text-carbon"
            >
              {order.heard.join(', ')}
            </motion.p>
          ) : (
            <p className="font-hand text-carbon/50">…</p>
          )}

          {order && (
            <>
              <ul className="mt-4 grid grid-cols-[auto_1fr_auto] gap-x-3 gap-y-2">
                {order.lines.map((line) =>
                  editing ? (
                    <EditLine key={line.id} orderId={order.id} line={line} />
                  ) : (
                    // The fingerprint is in the key: a changed line gets a new key,
                    // so React mounts it fresh and it stamps in again. Unchanged lines keep theirs.
                    <SlipLine
                      key={`${line.id}:${fingerprint(line)}`}
                      orderId={order.id}
                      line={line}
                      delay={delayFor(line.id)}
                      changed={changedIds.includes(line.id)}
                    />
                  ),
                )}
                {order.lines.map((line) => (
                  // The fingerprint is in the key: a changed line gets a new key,
                  // so React mounts it fresh and it stamps in again. Unchanged lines keep theirs.
                  <SlipLine
                    key={`${line.id}:${fingerprint(line)}`}
                    line={line}
                    orderId={order.id}
                    delay={delayFor(line.id)}
                    changed={changedIds.includes(line.id)}
                  />
                ))}
              </ul>

              <div className="mt-4 flex items-baseline justify-between border-t-2 border-dashed border-ink/40 pt-2">
                <span>Total</span>
                {/* Stamped last; a new total (new key) stamps again */}
                <motion.span
                  key={order.total}
                  {...stamp}
                  transition={{ duration: STAMP, delay: totalDelay, ease: 'easeOut' }}
                  className="text-total font-bold leading-none font-stretch-condensed"
                >
                  {formatRupees(order.total)}
                </motion.span>
              </div>

              {stale && !editing && (
                // The server thinks this customer left. You decide.
                <div role="alert" className="mt-4 border-2 border-chili p-2">
                  <p className="font-semibold text-chili">Customer chala gaya?</p>
                  <div className="mt-1 flex gap-2">
                    <button type="button" onClick={() => keepOrder(order.id)} className="min-h-12 flex-1 border-2 border-ink font-semibold">
                      Keep
                    </button>
                    <button type="button" onClick={() => discardOrder(order.id)} className="min-h-12 flex-1 bg-chili font-semibold text-white">
                      Discard
                    </button>
                  </div>
                </div>
              )}

              {confirmed ? (
                // Waiting for payment: stays on the rail, stamped, bill one tap away
                <button
                  type="button"
                  onClick={() => openBill(order.id)}
                  className="mt-4 min-h-12 w-full border-2 border-ink font-semibold text-ink"
                >
                  Bill dikhao
                </button>
              ) : editing ? (
                <>
                  <button
                    type="button"
                    onClick={() => {
                      setEditing(false)
                      setAskDiscard(false)
                    }}
                    className="mt-4 min-h-12 w-full bg-ink font-semibold text-slip"
                  >
                    Done
                  </button>
                  {askDiscard ? (
                    <div className="mt-2 flex items-center gap-2">
                      <span className="font-semibold text-chili">Pakka discard?</span>
                      <button type="button" onClick={() => discardOrder(order.id)} className="min-h-12 flex-1 bg-chili font-semibold text-white">
                        Haan
                      </button>
                      <button type="button" onClick={() => setAskDiscard(false)} className="min-h-12 flex-1 border-2 border-ink font-semibold">
                        Nahi
                      </button>
                    </div>
                  ) : (
                    <button type="button" onClick={() => setAskDiscard(true)} className="mt-1 min-h-12 w-full font-semibold text-chili">
                      Discard slip
                    </button>
                  )}
                </>
              ) : (
                <>
                  <button
                    type="button"
                    onClick={confirm}
                    disabled={confirming}
                    className="mt-4 min-h-12 w-full bg-ink font-semibold text-slip"
                  >
                    Confirm
                  </button>
                  {/* Small text button, as the plan's slip anatomy says */}
                  <button type="button" onClick={() => setEditing(true)} className="mt-1 min-h-12 w-full font-semibold text-steel-dark">
                    Edit
                  </button>
                </>
              )}
            </>
          )}
        </div>
      </motion.div>
    </motion.article>
  )
}
