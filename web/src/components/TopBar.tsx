import { startListening } from '../audio/micController'
import { useCounterStore, useSpikeOrders } from '../state/store'
import { PauseButton } from './PauseButton'
import { PushButton } from './PushButton'
import { SmartToggle } from './SmartToggle'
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
  const mic = useCounterStore((s) => s.mic)
  const doneCount = useSpikeOrders().length
  const setHisaabOpen = useCounterStore((s) => s.setHisaabOpen)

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
    // Tablet: three columns, the outer two share space equally, so the name sits
    // in the exact centre. Phone: just status on the left, done-count on the right.
    <header className="flex items-center justify-between gap-3 px-4 py-3 md:grid md:grid-cols-[1fr_auto_1fr] md:gap-4 md:px-6">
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

      <h1 className="stamped hidden text-title font-bold font-stretch-semi-condensed text-steel-dark md:block">
        OrderSuno
      </h1>

      <div className="flex justify-end gap-3">
        {/* Phone: the spike becomes this badge (plan 4.2). Tapping it opens the hisaab. */}
        <button
          type="button"
          onClick={() => setHisaabOpen(true)}
          aria-label={`${doneCount} done. Hisaab kholo`}
          className="stamped min-h-12 shrink-0 border-2 border-steel-dark px-3 font-bold text-steel-dark md:hidden"
        >
          {doneCount} done
        </button>
        {/* Phone: Pause appears once the mic is on (before that, "Mic chalu karo"
            needs the room, and there's nothing to pause). Tablet: always there. */}
        <PauseButton className={mic === 'on' ? 'shrink-0' : 'hidden md:block'} />
        <PushButton onClick={() => setHisaabOpen(true)} className="hidden md:block">
          Hisaab
        <SmartToggle />
        <PushButton onClick={() => setPaused(!paused)} disabled={status === 'offline'}>
          {paused ? 'Resume' : 'Pause'}
        </PushButton>
      </div>
    </header>
  )
}
