import { useIsOwner } from '../state/auth'
import { useCounterStore, type SetupTab } from '../state/store'
import { Accounts } from './Accounts'
import { MenuEditor } from './MenuEditor'
import { OperatorVoice } from './OperatorVoice'
import { Sheet } from './Sheet'
import { ShopSettings } from './ShopSettings'
import { SmartToggle } from './SmartToggle'

// ownerOnly: the server refuses staff here, so staff don't see the tab.
const TABS: { id: SetupTab; label: string; ownerOnly?: boolean }[] = [
  { id: 'voice', label: 'Awaaz', ownerOnly: true },
  { id: 'menu', label: 'Menu', ownerOnly: true },
  { id: 'upi', label: 'UPI', ownerOnly: true },
  { id: 'smart', label: 'Smart' },
  { id: 'account', label: 'Account' },
]

const TITLES: Record<SetupTab, string> = {
  voice: 'Operator ki awaaz',
  menu: 'Menu aur daam',
  upi: 'Bill ka UPI',
  smart: 'Basic ya smart',
  account: 'Account aur staff',
}

// Setup: everything the shop sets once. Operator voice, menu, UPI, smart mode.
export function SetupSheet() {
  const isOwner = useIsOwner()
  const tabs = TABS.filter((t) => isOwner || !t.ownerOnly)
  const asked = useCounterStore((s) => s.setup)
  // Staff opening Setup land on the first tab they can use.
  const tab = asked && !tabs.some((t) => t.id === asked) ? tabs[0].id : asked
  const openSetup = useCounterStore((s) => s.openSetup)
  const close = useCounterStore((s) => s.closeSetup)
  const live = useCounterStore((s) => s.source === 'live')
  const shopLoaded = useCounterStore((s) => s.shop !== null)

  return (
    <Sheet open={tab !== null} onClose={close} label="Setup">
      <div className="perforated bg-white px-5 pt-8 pb-6 shadow-[4px_6px_0_var(--color-ink)] md:px-6">
        {/* Tabs: one tap between the things a shop sets. Phone: they share the
            width equally and the labels shrink, so all five fit on 320px. */}
        <div
          role="tablist"
          aria-label="Setup"
          className="grid border-2 border-ink"
          style={{ gridTemplateColumns: `repeat(${tabs.length}, minmax(0, 1fr))` }}
        >
          {tabs.map((t) => (
            <button
              key={t.id}
              type="button"
              role="tab"
              aria-selected={tab === t.id}
              onClick={() => openSetup(t.id)}
              className={`min-h-12 truncate px-1 text-label font-semibold md:text-body ${tab === t.id ? 'bg-ink text-slip' : 'text-ink'}`}
            >
              {t.label}
            </button>
          ))}
        </div>

        {tab && <h2 className="mt-5 mb-4 text-heading font-bold font-stretch-semi-condensed">{TITLES[tab]}</h2>}

        {/* Account works offline too: logging out needs no socket */}
        {!live && tab !== 'account' ? (
          <p className="text-steel-dark">Server se connect hone par setup khulega.</p>
        ) : (
          <>
            {tab === 'voice' && <OperatorVoice />}
            {tab === 'menu' && <MenuEditor />}
            {/* key: start the form from the saved values once they arrive */}
            {tab === 'upi' && <ShopSettings key={shopLoaded ? 'loaded' : 'empty'} />}
            {tab === 'smart' && <SmartToggle detailed />}
            {tab === 'account' && <Accounts />}
          </>
        )}

        <button type="button" onClick={close} className="mt-6 min-h-12 w-full border-2 border-ink font-semibold">
          Band karo
        </button>
      </div>
    </Sheet>
  )
}
