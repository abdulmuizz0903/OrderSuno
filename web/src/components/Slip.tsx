import { formatDetails, formatQuantity, formatRupees } from '../lib/format'
import { customerNumber, type RailSlip } from '../state/store'
import type { ClipColor, OrderLine } from '../types/contract'
import { Scribble } from './Scribble'

// How each slip hangs, fixed per customer so C1 never jumps on an update:
// tilt in degrees, how far off-centre the clip grips it, how low it hangs.
const hangs = [
  { tilt: -1.8, shift: -10, drop: 0 },
  { tilt: 1.4, shift: 8, drop: 7 },
  { tilt: -1.1, shift: 3, drop: 3 },
  { tilt: 2.0, shift: -6, drop: 10 },
  { tilt: -1.5, shift: 12, drop: 5 },
  { tilt: 1.2, shift: -4, drop: 1 },
]
const hangFor = (customerId: string) =>
  hangs[(customerNumber(customerId) - 1 + hangs.length) % hangs.length]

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

// The one-tap fix on a flagged line.
function FlagChip({ line }: { line: OrderLine }) {
  if (!line.suggestion) {
    return <span className="block font-medium">Menu mein nahi</span>
  }
  return (
    <button
      type="button"
      aria-label={`Accept ${line.suggestion}`}
      className="mt-1 min-h-12 rounded-full border-2 border-chili bg-white/60 px-4 font-semibold text-chili"
    >
      {line.suggestion}?
    </button>
  )
}

// One printed row: quantity | name and details | price.
function SlipLine({ line }: { line: OrderLine }) {
  const details = formatDetails(line)
  return (
    // baseline: the small price sits on the same line as the big name
    <li
      className={`col-span-3 grid grid-cols-subgrid items-baseline ${line.needs_review ? 'text-chili' : ''}`}
    >
      {/* Quantity and name are what the kitchen needs at a glance: 22px bold */}
      <span className="text-right text-title font-bold">
        {line.needs_review && '? '}
        {formatQuantity(line)}
      </span>
      <span>
        <span className="text-title font-bold">{line.name}</span>
        {details && <span className="block text-steel-dark">{details}</span>}
        {line.needs_review && <FlagChip line={line} />}
      </span>
      <span className="text-right">{formatRupees(line.line_total)}</span>
    </li>
  )
}

export function Slip({ slip }: { slip: RailSlip }) {
  const { order, handwriting } = slip
  const serial = order?.id.replace(/\D/g, '')
  const hang = hangFor(slip.customerId)

  return (
    <article aria-label={`Slip ${slip.customerId}`} className="flex w-72 shrink-0 flex-col items-center">
      <Clip color={slip.color} label={slip.customerId} />

      {/* Wrapper swings from its top centre and carries the shadow.
          drop-shadow follows the masked shape; box-shadow would be cut off. */}
      <div
        style={{
          transform: `translate(${hang.shift}px, ${hang.drop}px) rotate(${hang.tilt}deg)`,
          // swing from the point the clip holds, not from the paper's centre
          transformOrigin: `calc(50% - ${hang.shift}px) 0`,
        }}
        className="-mt-3 w-full drop-shadow-[3px_4px_0_var(--color-ink)]"
      >
        <div className="perforated paper px-5 pt-7 pb-5">
          {serial && <p className="text-right text-label text-chili">No. {serial}</p>}

          {/* Live handwriting while they speak; afterwards, the small heard record */}
          {handwriting ? (
            // key = turnId: a new turn starts fresh handwriting (contract rule)
            <Scribble key={handwriting.turnId} text={handwriting.text} />
          ) : order ? (
            // One quiet line once printed, so the eye goes to the print, not the scribble
            <p className="font-hand line-clamp-1 text-carbon">{order.heard.join(', ')}</p>
          ) : (
            <p className="font-hand text-carbon/50">…</p>
          )}

          {order && (
            <>
              <ul className="mt-4 grid grid-cols-[auto_1fr_auto] gap-x-3 gap-y-2">
                {order.lines.map((line) => (
                  <SlipLine key={line.id} line={line} />
                ))}
              </ul>

              <div className="mt-4 flex items-baseline justify-between border-t-2 border-dashed border-ink/40 pt-2">
                <span>Total</span>
                <span className="text-total font-bold leading-none font-stretch-condensed">
                  {formatRupees(order.total)}
                </span>
              </div>

              {/* Wired up in step 5 */}
              <button type="button" className="mt-4 min-h-12 w-full bg-ink font-semibold text-slip">
                Confirm
              </button>
            </>
          )}
        </div>
      </div>
    </article>
  )
}
