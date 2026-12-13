import { startListening } from '../audio/micController'
import { isKitchen } from '../lib/view'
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

// Kitchen screen: just whether it's connected, and what it is. No controls.
function KitchenBar() {
  const connection = useCounterStore((s) => s.connection)
  const open = connection === 'open'
  return (
    <header className="flex items-center justify-between gap-4 px-4 py-3 md:px-6">
      <div className="flex items-center gap-3">
        <span aria-hidden="true" className={`size-3 shrink-0 rounded-full ${open ? 'bg-parrot' : 'bg-steel-deep'}`} />
        <p role="status" className="font-medium">
          {open ? 'Kitchen screen' : connection === 'connecting' ? 'Server se jod raha hoon…' : 'Connect nahi hai'}
        </p>
      </div>
      <h1 className="stamped text-title font-bold font-stretch-semi-condensed text-steel-dark">OrderSuno · Kitchen</h1>
    </header>
  )
}

function MicButton({ className = '' }: { className?: string }) {
  const mic = useCounterStore((s) => s.mic)
  return (
    <PushButton onClick={startListening} disabled={mic === 'starting'} className={className}>
      {mic === 'off' || mic === 'starting' ? 'Mic chalu karo' : 'Dobara try karo'}
    </PushButton>
  )
}

export function TopBar() {
  if (isKitchen) return <KitchenBar />
  return <CounterBar />
}

function CounterBar() {
  const connection = useCounterStore((s) => s.connection)
  const paused = useCounterStore((s) => s.paused)
  const mic = useCounterStore((s) => s.mic)
  const doneCount = useSpikeOrders().length
  const setHisaabOpen = useCounterStore((s) => s.setHisaabOpen)
  const openSetup = useCounterStore((s) => s.openSetup)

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

  const micNeedsTap = status === 'micOff' || status === 'micDenied' || status === 'micFailed'

  return (
    // Tablet: three columns, the outer two share space equally, so the name sits
    // in the exact centre. Phone: just status on the left, done-count on the right.
    <>
    <header className="flex items-center justify-between gap-3 px-4 py-3 md:grid md:grid-cols-[1fr_auto_1fr] md:gap-4 md:px-6">
      <div className="flex min-w-0 items-center gap-3">
        <span aria-hidden="true" className={`size-3 shrink-0 rounded-full ${dotStyle[status]}`} />
        {/* role="status" makes screen readers announce the change */}
        <p role="status" className={`min-w-0 font-medium ${status === 'micDenied' || status === 'micFailed' ? 'text-chili' : ''}`}>
          {statusText[status]}
        </p>
        {micNeedsTap ? (
          // Browsers only allow audio after a tap, so the first start is a button.
          // Phone: it lives in the second row, where it has room.
          <MicButton className="hidden shrink-0 md:block" />
        ) : (
          <Waveform active={status === 'listening'} />
        )}
      </div>

      <h1 className="stamped hidden text-title font-bold font-stretch-semi-condensed text-steel-dark md:block">
        OrderSuno
      </h1>

      <div className="flex justify-end gap-3">
        {/* Phone: the spike becomes this badge. Tapping it opens the hisaab. */}
        <button
          type="button"
          onClick={() => setHisaabOpen(true)}
          aria-label={`${doneCount} done. Hisaab kholo`}
          className="stamped min-h-12 shrink-0 border-2 border-steel-dark px-3 font-bold text-steel-dark md:hidden"
        >
          {doneCount} done
        </button>
        <SmartToggle className="hidden shrink-0 xl:flex" />
        {/* Phone: Pause sits in the second row. Tablet: always here. */}
        <PauseButton className="hidden md:block" />
        <PushButton onClick={() => setHisaabOpen(true)} className="hidden md:block">
          Hisaab
        </PushButton>
        {/* Operator voice, menu, UPI, smart mode, account. Tablet: a word. Phone: a gear. */}
        <PushButton onClick={() => openSetup('voice')} className="hidden shrink-0 md:block">
          Setup
        </PushButton>
        <PushButton
          onClick={() => openSetup('voice')}
          aria-label="Setup"
          className="flex w-12 shrink-0 items-center justify-center px-0! md:hidden"
        >
          {/* A cog: eight teeth around a ring */}
          <svg aria-hidden="true" viewBox="0 0 24 24" width="26" height="26" fill="currentColor" className="shrink-0">
            <path
              fillRule="evenodd"
              d="M10.3 1.5h3.4l.5 2.6c.6.2 1.2.5 1.7.9l2.5-.9 1.7 2.9-2 1.8c.1.6.1 1.2 0 1.8l2 1.8-1.7 2.9-2.5-.9c-.5.4-1.1.7-1.7.9l-.5 2.6h-3.4l-.5-2.6c-.6-.2-1.2-.5-1.7-.9l-2.5.9-1.7-2.9 2-1.8c-.1-.6-.1-1.2 0-1.8l-2-1.8 1.7-2.9 2.5.9c.5-.4 1.1-.7 1.7-.9zM12 8.2a3.3 3.3 0 1 0 0 6.6 3.3 3.3 0 0 0 0-6.6z"
              transform="translate(0 1)"
            />
          </svg>
        </PushButton>
      </div>
    </header>
    {/* Phone and tablet: the header has no room, so the Smart switch gets its own slim row.
        Phone: the mic button (or Pause, once listening) shares it, on the left under the thumb. */}
    <div className="flex items-center justify-between gap-3 px-4 pb-2 md:justify-end md:px-6 xl:hidden">
      <div className="md:hidden">{micNeedsTap ? <MicButton className="shrink-0" /> : <PauseButton className="shrink-0" />}</div>
      <SmartToggle className="flex" showReader />
    </div>
    </>
  )
}