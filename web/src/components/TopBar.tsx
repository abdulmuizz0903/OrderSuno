import { startListening } from '../audio/micController'
import { useCounterStore } from '../state/store'
import { PushButton } from './PushButton'
import { Waveform } from './Waveform'

type Status = 'listening' | 'paused' | 'connecting' | 'offline' | 'micOff' | 'micDenied' | 'micFailed'

const statusText: Record<Status, string> = {
  listening: 'Sun raha hoon',
  connecting: 'Server se jod raha hoon…',
  paused: 'Ruka hua hoon',
  offline: 'Connect nahi hai',
  micOff: 'Mic band hai',
  micDenied: 'Mic ki permission nahi mili. Address bar ke lock icon se allow karein.',
  micFailed: 'Mic chalu nahi hua. Check karein ki mic laga hai aur koi aur app use nahi kar raha.',
}

const dotStyle: Record<Status, string> = {
  listening: 'bg-chili',
  paused: 'border-2 border-steel-dark', // hollow ring
  connecting: 'border-2 border-steel-dark',
  offline: 'bg-steel-deep',
  micOff: 'border-2 border-steel-dark',
  micDenied: 'bg-chili',
  micFailed: 'bg-chili',
}

export function TopBar() {
  const connection = useCounterStore((s) => s.connection)
  const paused = useCounterStore((s) => s.paused)
  const setPaused = useCounterStore((s) => s.setPaused)
  const mic = useCounterStore((s) => s.mic)

  // One status, in priority order: no connection, then mic problems, then paused.
  const status: Status =
    connection === 'connecting'
      ? 'connecting'
      : connection !== 'open'
      ? 'offline'
      : mic === 'denied'
        ? 'micDenied'
        : mic === 'failed'
          ? 'micFailed'
          : mic !== 'on'
          ? 'micOff'
          : paused
            ? 'paused'
            : 'listening'

  return (
    // Three columns: the outer two always share space equally,
    // so the name sits in the exact centre whatever is on either side.
    <header className="grid grid-cols-[1fr_auto_1fr] items-center gap-4 px-6 py-3">
      <div className="flex items-center gap-3">
        <span aria-hidden="true" className={`size-3 shrink-0 rounded-full ${dotStyle[status]}`} />
        {/* role="status" makes screen readers announce the change */}
        <p role="status" className={`font-medium ${status === 'micDenied' || status === 'micFailed' ? 'text-chili' : ''}`}>
          {statusText[status]}
        </p>
        {status === 'micOff' || status === 'micDenied' || status === 'micFailed' ? (
          // Browsers only allow audio after a tap, so the first start is a button.
          <PushButton onClick={startListening} disabled={mic === 'starting'} className="shrink-0">
            {status === 'micOff' ? 'Mic chalu karo' : 'Dobara try karo'}
          </PushButton>
        ) : (
          <Waveform active={status === 'listening'} />
        )}
      </div>

      <h1 className="stamped text-title font-bold font-stretch-semi-condensed text-steel-dark">
        OrderSuno
      </h1>

      <div className="flex justify-end gap-3">
        <PushButton onClick={() => setPaused(!paused)} disabled={connection !== 'open'}>
          {paused ? 'Resume' : 'Pause'}
        </PushButton>
        {/* Hisaab page is P1; the button is here so the layout is final. */}
        <PushButton>Hisaab</PushButton>
      </div>
    </header>
  )
}
