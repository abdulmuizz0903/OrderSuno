import { useEffect, useState } from 'react'
import { getSettings, setSmartMode } from '../api/counterApi'
import { useCounterStore, type ServerSettings } from '../state/store'

// What each part of the pipeline is called on screen. Read-back isn't listed:
// the counter doesn't speak.
const PART_NAMES: Record<string, string> = {
  transcription: 'Sunna (speech to text)',
  reducer: 'Samajhna (order padhna)',
  diarization: 'Pehchaan (kaun bola)',
}

// What reads the orders, in a few words. Older servers don't send `reducer`.
function readerLabel(s: ServerSettings): string {
  if (s.reducer) return s.reducer.label
  const c = s.components.reducer
  return c?.smart ? c.active : 'Rules'
}

// Smart mode on/off. Basic mode runs on this computer with no keys: Whisper
// hears, rules read the order. Smart mode swaps in the AI parts that are set
// up (a local Gemma, or Gemini; Sarvam for speech). A part whose key is
// missing stays on basic and says so.
// Two looks: a switch for the top bar, and a detailed panel for Setup.
// Both read the same settings from the store, so they never disagree.
export function SmartToggle({ className = '', detailed = false, showReader = false }: {
  className?: string
  detailed?: boolean
  showReader?: boolean // always show what reads orders, even on narrow screens
}) {
  const live = useCounterStore((s) => s.source === 'live')
  const connection = useCounterStore((s) => s.connection)
  const settings = useCounterStore((s) => s.serverSettings)
  const setSettings = useCounterStore((s) => s.setServerSettings)
  const [busy, setBusy] = useState(false)

  // Fetch again whenever the connection comes back: if the server started
  // after the page, the switch still appears.
  useEffect(() => {
    if (!live || connection !== 'open') return
    getSettings()
      .then(setSettings)
      .catch(() => setSettings(null))
  }, [live, connection, setSettings])

  if (!live || !settings) {
    return detailed ? <p className="text-steel-dark">Server se connect hone par dikhega.</p> : null
  }

  async function toggle() {
    if (!settings) return
    setBusy(true)
    try {
      setSettings(await setSmartMode(!settings.smart_mode))
    } catch {
      // Leave it as it was; the connection banner covers server trouble.
    } finally {
      setBusy(false)
    }
  }

  const on = settings.smart_mode
  const parts = Object.entries(settings.components).filter(([part]) => part in PART_NAMES)
  const reader = readerLabel(settings)
  // Only the order reader matters enough to flag in red; a missing speech key
  // just means Whisper keeps listening.
  const readerMissing = on ? settings.components.reducer?.missing_key : null

  if (detailed) {
    return (
      <div className="flex flex-col gap-4">
        <p>
          <b>Basic</b> isi computer par chalta hai, bina kisi key ke: Whisper sunta hai, rules order padhte hain.{' '}
          <b>Smart</b> mein jo AI set hai woh chalta hai: order padhne ke liye Gemma (isi computer par) ya Gemini,
          sunne ke liye Sarvam. Jis hisse ki key nahi hai, woh basic par hi chalta rahega.
        </p>
        <SmartSwitch on={on} busy={busy} onToggle={toggle} reader={reader} large />
        <ul className="flex flex-col divide-y-2 divide-dashed divide-ink/30">
          {parts.map(([part, c]) => (
            <li key={part} className="flex flex-wrap items-baseline justify-between gap-x-4 py-2">
              <span className="font-semibold">{PART_NAMES[part]}</span>
              <span className={c.smart ? 'text-parrot' : 'text-steel-dark'}>
                {c.active}
                {c.missing_key && <span className="text-steel-dark"> · {c.missing_key} set nahi hai</span>}
              </span>
            </li>
          ))}
        </ul>
      </div>
    )
  }

  // Hover / long-press shows what each part is running right now.
  const detail = parts
    .map(([part, c]) => `${PART_NAMES[part]}: ${c.active}${c.missing_key ? ` (${c.missing_key} set nahi)` : ''}`)
    .join('\n')

  return (
    <div className={`items-center gap-3 ${className}`}>
      {readerMissing && (
        <p role="alert" className="max-w-44 text-right text-label font-semibold text-chili">
          {readerMissing} set nahi, rules chal rahe hain
        </p>
      )}
      <SmartSwitch on={on} busy={busy} onToggle={toggle} reader={reader} title={detail} large={false} showReader={showReader} />
    </div>
  )
}

function SmartSwitch({ on, busy, onToggle, reader, title, large = false, showReader = false }: {
  on: boolean
  busy: boolean
  onToggle: () => void
  reader: string
  title?: string
  large?: boolean
  showReader?: boolean
}) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={on}
      aria-label={`Smart mode ${on ? 'on' : 'off'}. Order padh raha hai: ${reader}`}
      title={title}
      disabled={busy}
      onClick={onToggle}
      className={[
        'flex shrink-0 items-center gap-2 border-2 border-ink bg-white/35 text-left text-ink',
        'shadow-[2px_2px_0_var(--color-ink)] active:translate-x-[2px] active:translate-y-[2px] active:shadow-none',
        'disabled:opacity-60',
        large ? 'min-h-14 self-start px-4' : 'min-h-12 px-3',
      ].join(' ')}
    >
      {/* The track and knob: knob right and green when on. */}
      <span aria-hidden="true" className={`relative h-6 w-11 shrink-0 border-2 border-ink ${on ? 'bg-parrot' : 'bg-steel'}`}>
        <span className={`absolute top-[2px] size-4 bg-ink transition-[left] duration-150 ${on ? 'left-[21px]' : 'left-[2px]'}`} />
      </span>
      <span className="flex flex-col leading-tight">
        <span className="font-bold">Smart {on ? 'ON' : 'OFF'}</span>
        <span className={`text-label ${large || showReader ? '' : 'hidden xl:block'} ${on ? 'text-ink' : 'text-steel-dark'}`}>{reader}</span>
      </span>
    </button>
  )
}
