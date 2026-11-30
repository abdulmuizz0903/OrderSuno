import { useCounterStore } from '../state/store'
import { PushButton } from './PushButton'

// Pause / Resume. In the top bar on a tablet; at the bottom on a phone,
// where the thumb is. One component so both behave the same.
export function PauseButton({ className = '' }: { className?: string }) {
  const paused = useCounterStore((s) => s.paused)
  const setPaused = useCounterStore((s) => s.setPaused)
  const connected = useCounterStore((s) => s.connection === 'open')
  return (
    <PushButton onClick={() => setPaused(!paused)} disabled={!connected} className={className}>
      {paused ? 'Resume' : 'Pause'}
    </PushButton>
  )
}
