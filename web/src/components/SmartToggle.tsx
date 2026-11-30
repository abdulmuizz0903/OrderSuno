import { useEffect, useState } from 'react'
import { getSettings, setSmartMode } from '../api/counterApi'
import { useCounterStore } from '../state/store'
import { PushButton } from './PushButton'

// What each part of the pipeline is called on screen. Read-back isn't listed:
// the counter doesn't speak.
const PART_NAMES: Record<string, string> = {
  transcription: 'Sunna (speech to text)',
  reducer: 'Samajhna (order padhna)',
  diarization: 'Pehchaan (kaun bola)',
}

// Basic mode runs on local models with no keys. Smart mode swaps in Sarvam
// and Gemini; any part whose key is missing says so and stays on basic.
// Two looks: a compact button for the top bar, and a detailed panel for Setup.
// Both read the same settings from the store, so they never disagree.
export function SmartToggle({ className = '', detailed = false }: { className?: string; detailed?: boolean }) {
  const live = useCounterStore((s) => s.source === 'live')
  const settings = useCounterStore((s) => s.serverSettings)
  const setSettings = useCounterStore((s) => s.setServerSettings)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!live) return
    getSettings()
      .then(setSettings)
      .catch(() => setSettings(null))
  }, [live, setSettings])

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

  const parts = Object.entries(settings.components).filter(([part]) => part in PART_NAMES)

  if (detailed) {
    return (
      <div className="flex flex-col gap-4">
        <p>
          Basic mode isi computer par chalta hai, bina kisi key ke. Smart mode Sarvam aur Gemini se tez aur behtar
          sunta hai. Jis hisse ki key nahi hai, woh basic par hi chalta rahega.
        </p>
        <ul className="flex flex-col divide-y-2 divide-dashed divide-ink/30">
          {parts.map(([part, c]) => (
            <li key={part} className="flex flex-wrap items-baseline justify-between gap-x-4 py-2">
              <span className="font-semibold">{PART_NAMES[part]}</span>
              <span className={c.missing_key ? 'text-chili' : c.smart ? 'text-parrot' : 'text-steel-dark'}>
                {c.active}
                {c.missing_key && ` · ${c.missing_key} not set`}
              </span>
            </li>
          ))}
        </ul>
        {settings.cloud_only ? (
          <p className="font-semibold">Is online demo mein smart mode hamesha chalu rehta hai.</p>
        ) : (
          <button
            type="button"
            onClick={() => void toggle()}
            disabled={busy}
            aria-pressed={settings.smart_mode}
            className="min-h-14 bg-ink px-6 text-title font-bold text-slip disabled:opacity-60"
          >
            {settings.smart_mode ? 'Smart mode band karo' : 'Smart mode chalu karo'}
          </button>
        )}
        {settings.message && (
          <p role="alert" className="font-semibold text-chili">
            {settings.message}
          </p>
        )}
      </div>
    )
  }

  // The online demo has nothing to switch; the top bar stays uncluttered.
  if (settings.cloud_only && !settings.message) return null

  // Hover shows what each part is running right now.
  const detail = parts.map(([part, c]) => `${PART_NAMES[part]}: ${c.active}`).join('\n')

  return (
    <div className={`items-center gap-3 ${className}`}>
      {settings.message && (
        <p role="alert" className="max-w-56 text-right text-label font-semibold text-chili">
          {settings.message}
        </p>
      )}
      <PushButton onClick={() => void toggle()} disabled={busy} aria-pressed={settings.smart_mode} title={detail}>
        Smart {settings.smart_mode ? 'on' : 'off'}
      </PushButton>
    </div>
  )
}
