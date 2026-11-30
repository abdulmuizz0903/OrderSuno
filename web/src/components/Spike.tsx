import { motion } from 'framer-motion'
import { formatRupees } from '../lib/format'
import { useSpikeOrders } from '../state/store'

// Bills land at a careless angle on the spike, but each keeps its angle.
const angles = [-7, 5, -3, 8, -5, 3]
const angleFor = (orderId: string) => angles[Number(orderId.replace(/\D/g, '')) % angles.length]

const MAX_SHOWN = 7 // the pile stops growing on screen; the count keeps going

// A bill spike standing on the counter: a nail on a small round base,
// finished bills stabbed through the middle and piled on it.
// Its parent positions it; the "N done" count lives on the counter edge.
export function Spike() {
  const orders = useSpikeOrders() // newest first
  const pile = orders.slice(0, MAX_SHOWN)

  return (
    <div aria-hidden="true" className="relative flex h-56 w-40 flex-col items-center justify-end">
      {/* The nail: thin, sharp tip, behind the bills */}
      <span className="rail-face absolute top-0 bottom-3 left-1/2 w-1.5 -translate-x-1/2 border-x border-steel-deep [clip-path:polygon(50%_0,100%_10%,100%_100%,0_100%,0_10%)]" />

      {/* The pile. Newest is highest and in front. */}
      <ol className="relative flex flex-col items-center pb-1">
        {pile.map((order, i) => (
          <motion.li
            key={order.id}
            // Same layoutId as the torn slip: Framer flies the slip from the rail to here
            layoutId={`bill-${order.id}`}
            transition={{ layout: { duration: 0.45, ease: [0.3, 0, 0.2, 1] } }}
            style={{ rotate: angleFor(order.id), zIndex: pile.length - i }}
            className={`paper relative flex h-10 w-36 items-center justify-between px-3 drop-shadow-[2px_2px_0_var(--color-ink)] ${i > 0 ? '-mt-7' : ''}`}
          >
            {/* where the nail went through */}
            <span className="absolute top-1/2 left-1/2 size-2.5 -translate-1/2 rounded-full bg-steel-dark" />
            {/* Only the top bill is readable; the rest are just edges in the pile */}
            {i === 0 && (
              <>
                <span className="font-semibold">{order.customer_id}</span>
                <span className="font-semibold">{formatRupees(order.total)}</span>
              </>
            )}
          </motion.li>
        ))}
      </ol>

      {/* The heavy round base, standing on the counter */}
      <span className="h-5 w-24 rounded-[50%] border border-steel-dark bg-linear-to-b from-steel-deep to-steel-dark shadow-[0_3px_0_rgb(30_34_43/0.35)]" />
    </div>
  )
}
