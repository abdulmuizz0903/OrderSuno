import { useEffect, useState } from 'react'
import { getSettings, setSmartMode, type ServerSettings } from '../api/counterApi'
import { isMockMode } from '../api/socket'
import { PushButton } from './PushButton'

// Basic mode runs on local models with no keys. Smart mode swaps in Sarvam
// and Gemini; any part whose key is missing says so and stays on basic.
export function SmartToggle() {
  const [settings, setSettings] = useState<ServerSettings | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    if (isMockMode()) return
    getSettings().then(setSettings).catch(() => setSettings(null))
  }, [])

  if (!settings) return null

  async function toggle() {
    if (!settings) return
    setBusy(true)
    try {
      setSettings(await setSmartMode(!settings.smart_mode))
    } finally {
      setBusy(false)
    }
  }

  const detail = Object.entries(settings.components)
    .map(([part, c]) => `${part}: ${c.active}`)
    .join('\n')

  return (
    <div className="flex items-center gap-3">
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
