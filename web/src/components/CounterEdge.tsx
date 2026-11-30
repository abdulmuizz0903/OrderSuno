import { motion } from 'framer-motion'
import { useCounterStore, useSpikeOrders } from '../state/store'
import { Spike } from './Spike'

// The front lip of the counter: what you (the operator) just said, the noise
// warning, and the bill spike standing on the right with its count.
export function CounterEdge() {
  const operatorLine = useCounterStore((s) => s.operatorLine)
  const noiseHigh = useCounterStore((s) => s.noiseHigh)
  const lastError = useCounterStore((s) => s.lastError) // from the server's error event, or a failed action
  const doneCount = useSpikeOrders().length

  return (
    <footer className="rail-face relative flex min-h-18 items-center gap-6 border-t-4 border-steel-dark px-6 py-3">
      <div className="min-w-0 flex-1">
        {lastError && (
          <p role="alert" className="font-semibold text-chili">
            {lastError}
          </p>
        )}
        {noiseHigh && (
          <p role="alert" className="font-semibold text-chili">
            Bahut shor hai. Phone ko customer ke paas rakhein.
          </p>
        )}
        {/* aria-live: screen readers read each new line as it arrives */}
        <p aria-live="polite" className="text-title">
          {operatorLine && (
            <>
              <span className="text-steel-dark">You: </span>“{operatorLine}”
            </>
          )}
        </p>
      </div>

      {/* The spike stands ON the counter: its bottom sits just inside the top edge */}
      {/* z-40: slips scrolling past go behind the spike, never in front of it */}
      <div className="absolute right-6 bottom-[calc(100%-12px)] z-40">
        <Spike />
      </div>
      {/* New count = new key = stamps in again, right as the bill lands */}
      <motion.p
        key={doneCount}
        initial={{ scale: 1.25, opacity: 0.4 }}
        animate={{ scale: 1, opacity: 1 }}
        transition={{ duration: 0.2, delay: 0.35, ease: 'easeOut' }}
        className="stamped w-40 text-center text-title font-bold text-steel-dark"
      >
        {doneCount} done
      </motion.p>
    </footer>
  )
}
