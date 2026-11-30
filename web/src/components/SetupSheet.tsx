import { useCounterStore, type SetupTab } from '../state/store'
import { MenuEditor } from './MenuEditor'
import { OperatorVoice } from './OperatorVoice'
import { Sheet } from './Sheet'
import { ShopSettings } from './ShopSettings'
import { SmartToggle } from './SmartToggle'

const TABS: { id: SetupTab; label: string }[] = [
  { id: 'voice', label: 'Awaaz' },
  { id: 'menu', label: 'Menu' },
  { id: 'upi', label: 'UPI' },
  { id: 'smart', label: 'Smart' },
]

const TITLES: Record<SetupTab, string> = {
  voice: 'Operator ki awaaz',
  menu: 'Menu aur daam',
  upi: 'Bill ka UPI',
  smart: 'Basic ya smart',
}

// Setup: everything the shop sets once. Operator voice, menu, UPI, smart mode.
export function SetupSheet() {
  const tab = useCounterStore((s) => s.setup)
  const openSetup = useCounterStore((s) => s.openSetup)
  const close = useCounterStore((s) => s.closeSetup)
  const live = useCounterStore((s) => s.source === 'live')
  const shopLoaded = useCounterStore((s) => s.shop !== null)

  return (
    <Sheet open={tab !== null} onClose={close} label="Setup">
      <div className="perforated bg-white px-5 pt-8 pb-6 shadow-[4px_6px_0_var(--color-ink)] md:px-6">
        {/* Tabs: one tap between the four things a shop sets */}
        <div role="tablist" aria-label="Setup" className="grid grid-cols-4 border-2 border-ink">
          {TABS.map((t) => (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={tab === t.id}
              onClick={() => openSetup(t.id)}
              className={`min-h-12 font-semibold ${tab === t.id ? 'bg-ink text-slip' : 'text-ink'}`}
            >
              {t.label}
            </button>
          ))}
        </div>

        {tab && <h2 className="mt-5 mb-4 text-heading font-bold font-stretch-semi-condensed">{TITLES[tab]}</h2>}

        {!live ? (
          <p className="text-steel-dark">Server se connect hone par setup khulega.</p>
        ) : (
          <>
            {tab === 'voice' && <OperatorVoice />}
            {tab === 'menu' && <MenuEditor />}
            {/* key: start the form from the saved values once they arrive */}
            {tab === 'upi' && <ShopSettings key={shopLoaded ? 'loaded' : 'empty'} />}
            {tab === 'smart' && <SmartToggle detailed />}
          </>
        )}

        <button type="button" onClick={close} className="mt-6 min-h-12 w-full border-2 border-ink font-semibold">
          Band karo
        </button>
      </div>
    </Sheet>
  )
}
