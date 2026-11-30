import { formatRupees } from '../lib/format'
import { useSpikeOrders } from '../state/store'

// Bills land at a careless angle on the spike, but each keeps its angle.
const angles = [-7, 5, -3, 8, -5, 3]
const angleFor = (orderId: string) => angles[Number(orderId.replace(/\D/g, '')) % angles.length]

const MAX_SHOWN = 7 // the pile stops growing on screen; the count keeps going

export function Spike() {
  const orders = useSpikeOrders() // newest first
  const pile = orders.slice(0, MAX_SHOWN)

  return (
    <aside aria-label={`Spike, ${orders.length} done`} className="mt-10 flex w-44 flex-col items-center">
      <div className="relative flex h-72 w-full flex-col items-center justify-end">
        {/* The rod: behind the bills, with a sharp tip above them */}
        <span
          aria-hidden="true"
          className="rail-face absolute top-0 bottom-2 left-1/2 w-2 -translate-x-1/2 border-x border-steel-deep [clip-path:polygon(50%_0,100%_8%,100%_100%,0_100%,0_8%)]"
        />

        {/* The pile. Newest is highest and in front. */}
        <ol className="relative flex flex-col items-center pb-1">
          {pile.map((order, i) => (
            <li
              key={order.id}
              style={{ transform: `rotate(${angleFor(order.id)}deg)`, zIndex: pile.length - i }}
              className={`paper relative flex h-10 w-36 items-center justify-between px-3 drop-shadow-[2px_2px_0_var(--color-ink)] ${i > 0 ? '-mt-7' : ''}`}
            >
              {/* where the rod went through */}
              <span aria-hidden="true" className="absolute top-1/2 left-1/2 size-2.5 -translate-1/2 rounded-full bg-steel-dark" />
              {/* Only the top bill is readable; the rest are just edges in the pile */}
              {i === 0 && (
                <>
                  <span className="font-semibold">{order.customer_id}</span>
                  <span className="font-semibold">{formatRupees(order.total)}</span>
                </>
              )}
            </li>
          ))}
        </ol>

        {/* The base it stands on */}
        <span aria-hidden="true" className="rail-face h-4 w-28 rounded-full border border-steel-deep drop-shadow-[0_3px_0_rgb(30_34_43/0.25)]" />
      </div>

      <p className="stamped mt-3 text-title font-bold text-steel-dark">{orders.length} done</p>
    </aside>
  )
}
