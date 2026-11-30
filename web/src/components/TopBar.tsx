import { useCounterStore } from '../state/store'
import { PushButton } from './PushButton'
import { Waveform } from './Waveform'

type Status = 'listening' | 'paused' | 'offline'

const statusText: Record<Status, string> = {
  listening: 'Sun raha hoon',
  paused: 'Ruka hua hoon',
  offline: 'Connect nahi hai',
}

const dotStyle: Record<Status, string> = {
  listening: 'bg-chili',
  paused: 'border-2 border-steel-dark', // hollow ring
  offline: 'bg-steel-deep',
}

export function TopBar() {
  const connection = useCounterStore((s) => s.connection)
  const paused = useCounterStore((s) => s.paused)
  const setPaused = useCounterStore((s) => s.setPaused)
  // Someone is speaking if any slip has handwriting on it right now.
  const someoneSpeaking = useCounterStore((s) => Object.keys(s.handwriting).length > 0)

  const status: Status = connection !== 'open' ? 'offline' : paused ? 'paused' : 'listening'

  return (
    // Three columns: the outer two always share space equally,
    // so the name sits in the exact centre whatever is on either side.
    <header className="grid grid-cols-[1fr_auto_1fr] items-center gap-4 px-6 py-3">
      <div className="flex items-center gap-3">
        <span aria-hidden="true" className={`size-3 rounded-full ${dotStyle[status]}`} />
        {/* role="status" makes screen readers announce the change */}
        <p role="status" className="font-medium">
          {statusText[status]}
        </p>
        <Waveform active={status === 'listening' && someoneSpeaking} />
      </div>

      <h1 className="stamped text-title font-bold font-stretch-semi-condensed text-steel-dark">
        OrderSuno
      </h1>

      <div className="flex justify-end gap-3">
        <PushButton onClick={() => setPaused(!paused)} disabled={status === 'offline'}>
          {paused ? 'Resume' : 'Pause'}
        </PushButton>
        {/* Hisaab page is P1; the button is here so the layout is final. */}
        <PushButton>Hisaab</PushButton>
      </div>
    </header>
  )
}
