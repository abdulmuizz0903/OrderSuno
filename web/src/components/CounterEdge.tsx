import { motion } from 'framer-motion'
import { useEffect } from 'react'
import { useT } from '../lib/i18n'
import { useCounterStore, useSpikeOrders } from '../state/store'
import { Spike } from './Spike'

// The front lip of the counter: warnings (noise, errors) and the bill spike
// standing on the right with its count. The operator's own words aren't shown:
// everyone hears them, and with several customers it would only add noise.
export function CounterEdge() {
  const noiseHigh = useCounterStore((s) => s.noiseHigh)
  const lastError = useCounterStore((s) => s.lastError) // from the server's error event, or a failed action
  const clearError = useCounterStore((s) => s.clearError)
  const doneCount = useSpikeOrders().length
  const t = useT()

  // An error stays 6 seconds: long enough to read, then out of the way.
  useEffect(() => {
    if (!lastError) return
    const timer = window.setTimeout(clearError, 6000)
    return () => window.clearTimeout(timer)
  }, [lastError, clearError])

  return (
    // Phone: no counter edge at all (the done count is in the top bar), so the
    // slips get the whole screen. It only appears, as a slim strip, to show a warning.
    <footer
      className={[
        'rail-face relative min-h-12 items-center gap-4 border-t-4 border-steel-dark px-4 py-2',
        'md:flex md:min-h-18 md:gap-6 md:px-6 md:py-3',
        lastError || noiseHigh ? 'flex' : 'hidden',
      ].join(' ')}
    >
      <div className="min-w-0 flex-1">
        {lastError && (
          <p role="alert" className="font-semibold text-chili">
            {lastError}
          </p>
        )}
        {noiseHigh && (
          <p role="alert" className="font-semibold text-chili">
            {t('noise')}
          </p>
        )}
      </div>

      {/* The spike stands ON the counter: its bottom sits just inside the top edge */}
      {/* z-40: slips scrolling past go behind the spike, never in front of it */}
      <div className="absolute right-6 bottom-[calc(100%-12px)] z-40 hidden md:block">
        <Spike />
      </div>
      {/* New count = new key = stamps in again, right as the bill lands */}
      <motion.p
        key={doneCount}
        initial={{ scale: 1.25, opacity: 0.4 }}
        animate={{ scale: 1, opacity: 1 }}
        transition={{ duration: 0.2, delay: 0.35, ease: 'easeOut' }}
        className="stamped hidden w-40 text-center text-title font-bold text-steel-dark md:block"
      >
        {t('done', { n: doneCount })}
      </motion.p>
    </footer>
  )
}
