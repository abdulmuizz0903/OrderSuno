import { useEffect, useState } from 'react'
import { getSettings, setSmartMode, type ServerSettings } from '../api/counterApi'
import { useCounterStore } from '../state/store'
import { PushButton } from './PushButton'

// Basic mode runs on local models with no keys. Smart mode swaps in Sarvam
// and Gemini; any part whose key is missing says so and stays on basic.
// Only shown when talking to the real server (not in demo mode).
export function SmartToggle({ className = '' }: { className?: string }) {
  const live = useCounterStore((s) => s.source === 'live')
  const [settings, setSettings] = useState<ServerSettings | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (!live) return
    let cancelled = false
    getSettings()
      .then((next) => !cancelled && setSettings(next))
      .catch(() => !cancelled && setSettings(null))
    return () => {
      cancelled = true
    }
  }, [live])

  if (!live || !settings) return null

  async function toggle() {
    if (!settings) return
    setBusy(true)
    try {
      setSettings(await setSmartMode(!settings.smart_mode))
    } catch {
      // Leave the button as it was; the connection banner covers server trouble.
    } finally {
      setBusy(false)
    }
  }

  // Hover shows what each part is running right now.
  const detail = Object.entries(settings.components)
    .map(([part, c]) => `${part}: ${c.active}`)
    .join('\n')

  return (
    <div className={`items-center gap-3 ${className}`}>
      {settings.message && (
        <p role="alert" className="max-w-56 text-right text-label font-semibold text-chili">
          {settings.message}
        </p>
      )}
      <PushButton onClick={toggle} disabled={busy} aria-pressed={settings.smart_mode} title={detail}>
        Smart {settings.smart_mode ? 'on' : 'off'}
      </PushButton>
    </div>
  )
}
