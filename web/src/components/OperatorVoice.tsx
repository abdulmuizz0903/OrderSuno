import { useEffect, useRef, useState } from 'react'
import { enrollOperator, forgetOperator } from '../api/counterApi'
import { setFrameTap, startListening } from '../audio/micController'
import { useCounterStore } from '../state/store'
import { PushButton } from './PushButton'

const SECONDS = 10

// Something an operator really says, so the voice print matches their counter voice.
const SCRIPT =
  'Namaste! Bataiye, kya chahiye? Chai, samosa, maggi, sab taaza hai. ' +
  'Maggi spicy chalega? Aur kuch lenge? Theek hai, total nabbe rupaye hue.'

type Phase = 'idle' | 'recording' | 'saving' | 'done' | 'error'

// Setup → Awaaz: record the operator once, so their questions ("spicy
// chalega?") become context for the slips instead of a customer of their own.
// The counter is paused while recording, so this speech never makes a slip.
export function OperatorVoice() {
  const enrolled = useCounterStore((s) => s.operatorEnrolled)
  const micLevel = useCounterStore((s) => s.micLevel)
  const [phase, setPhase] = useState<Phase>('idle')
  const [left, setLeft] = useState(SECONDS)
  const [message, setMessage] = useState('')

  const frames = useRef<ArrayBuffer[]>([])
  const timer = useRef<number | undefined>(undefined)
  const wasPaused = useRef(false)

  // Leaving the sheet mid-recording: stop the tap and give the counter its ears back.
  useEffect(
    () => () => {
      window.clearInterval(timer.current)
      setFrameTap(null)
      if (timer.current !== undefined) useCounterStore.getState().setPaused(wasPaused.current)
    },
    [],
  )

  async function finish() {
    window.clearInterval(timer.current)
    timer.current = undefined
    setFrameTap(null)
    useCounterStore.getState().setPaused(wasPaused.current)
    setPhase('saving')
    try {
      const result = await enrollOperator(frames.current)
      setMessage(`${result.seconds} second awaaz yaad ho gayi.`)
      setPhase('done')
    } catch (err) {
      setMessage((err as Error).message)
      setPhase('error')
    }
  }

  async function record() {
    setMessage('')
    if (useCounterStore.getState().mic !== 'on') await startListening()
    if (useCounterStore.getState().mic !== 'on') {
      setMessage('Mic chalu nahi hua. Browser mein mic ki permission dein.')
      setPhase('error')
      return
    }
    const store = useCounterStore.getState()
    wasPaused.current = store.paused
    store.setPaused(true) // the counter stops listening while we record

    frames.current = []
    setFrameTap((frame) => frames.current.push(frame.slice(0)))
    setLeft(SECONDS)
    setPhase('recording')
    let remaining = SECONDS
    timer.current = window.setInterval(() => {
      remaining -= 1
      setLeft(remaining)
      if (remaining <= 0) void finish()
    }, 1000)
  }

  async function forget() {
    try {
      await forgetOperator()
      setMessage('Awaaz hata di. Ab aapki baat bhi customer ki tarah suni jayegi.')
      setPhase('idle')
    } catch (err) {
      setMessage((err as Error).message)
      setPhase('error')
    }
  }

  const recording = phase === 'recording'

  return (
    <div className="flex flex-col gap-4">
      <p>
        Counter par jo baat karta hai, uski awaaz ek baar record karein. Phir uske sawaal ("Maggi spicy
        chalega?") sahi customer ki slip par lagenge, aur uski apni slip nahi banegi.
      </p>

      <p className={`font-semibold ${enrolled ? 'text-parrot' : 'text-chili'}`} role="status">
        {enrolled === null ? 'Server se pata kar raha hoon…' : enrolled ? '✓ Awaaz record hai' : 'Abhi koi awaaz record nahi hai'}
      </p>

      {/* The line to read, big enough to read from arm's length */}
      <blockquote className="border-l-4 border-carbon bg-slip px-4 py-3 font-hand text-title leading-snug text-carbon">
        “{SCRIPT}”
      </blockquote>

      {recording && (
        <div className="flex items-center gap-4" aria-live="polite">
          {/* Level bar: proof the mic hears you */}
          <div className="h-3 flex-1 overflow-hidden rounded-full bg-steel">
            <div className="h-full bg-chili transition-[width] duration-75" style={{ width: `${Math.round(micLevel * 100)}%` }} />
          </div>
          <span className="w-28 text-right font-bold tabular-nums">{left} s baaki</span>
        </div>
      )}

      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          onClick={recording ? () => void finish() : () => void record()}
          disabled={phase === 'saving'}
          className="min-h-14 flex-1 bg-ink px-6 text-title font-bold text-slip disabled:opacity-60"
        >
          {recording
            ? 'Ho gaya'
            : phase === 'saving'
              ? 'Yaad kar raha hoon…'
              : enrolled
                ? 'Dobara record karo'
                : `Record karo (${SECONDS} s)`}
        </button>
        {enrolled && !recording && (
          <PushButton onClick={() => void forget()} disabled={phase === 'saving'}>
            Awaaz hatao
          </PushButton>
        )}
      </div>

      {message && (
        <p role="alert" className={phase === 'error' ? 'font-semibold text-chili' : 'font-semibold text-parrot'}>
          {message}
        </p>
      )}
    </div>
  )
}
