import { LANGS, useLang, useT, type Phrase } from '../lib/i18n'
import { useIsOwner } from '../state/auth'
import { useCounterStore, type SetupTab } from '../state/store'
import { Accounts } from './Accounts'
import { MenuEditor } from './MenuEditor'
import { OperatorVoice } from './OperatorVoice'
import { Sheet } from './Sheet'
import { ShopSettings } from './ShopSettings'
import { SmartToggle } from './SmartToggle'

// ownerOnly: the server refuses staff here, so staff don't see the tab.
const TABS: { id: SetupTab; label: Phrase | 'UPI'; ownerOnly?: boolean }[] = [
  { id: 'voice', label: 'tabVoice', ownerOnly: true },
  { id: 'menu', label: 'tabMenu', ownerOnly: true },
  { id: 'upi', label: 'UPI', ownerOnly: true },
  { id: 'smart', label: 'tabSmart' },
  { id: 'language', label: 'tabLanguage' },
  { id: 'account', label: 'tabAccount' },
]

const TITLES: Record<SetupTab, Phrase> = {
  voice: 'titleVoice',
  menu: 'titleMenu',
  upi: 'titleUpi',
  smart: 'titleSmart',
  language: 'titleLanguage',
  account: 'titleAccount',
}

// Setup → Bhasha: the screen's language, saved on this phone. Each name is
// written in its own script so anyone can find theirs.
function LanguagePicker() {
  const lang = useLang((s) => s.lang)
  const setLang = useLang((s) => s.setLang)
  const t = useT()
  return (
    <>
      <p className="mb-4 text-steel-dark">{t('langNote')}</p>
      <div role="radiogroup" aria-label={t('titleLanguage')} className="grid grid-cols-2 gap-2 md:grid-cols-3">
        {LANGS.map((l) => (
          <button
            key={l.code}
            type="button"
            role="radio"
            aria-checked={lang === l.code}
            lang={l.code === 'hinglish' ? 'hi-Latn' : l.code}
            onClick={() => setLang(l.code)}
            className={`min-h-12 border-2 border-ink px-3 text-left font-semibold ${lang === l.code ? 'bg-ink text-slip' : 'bg-white'}`}
          >
            {l.name}
          </button>
        ))}
      </div>
    </>
  )
}

// Setup: everything the shop sets once. Operator voice, menu, UPI, smart mode.
export function SetupSheet() {
  const isOwner = useIsOwner()
  const tabs = TABS.filter((x) => isOwner || !x.ownerOnly)
  const asked = useCounterStore((s) => s.setup)
  // Staff opening Setup land on the first tab they can use.
  const tab = asked && !tabs.some((x) => x.id === asked) ? tabs[0].id : asked
  const openSetup = useCounterStore((s) => s.openSetup)
  const close = useCounterStore((s) => s.closeSetup)
  const live = useCounterStore((s) => s.source === 'live')
  const shopLoaded = useCounterStore((s) => s.shop !== null)
  const t = useT()

  return (
    <Sheet open={tab !== null} onClose={close} label={t('setup')}>
      <div className="perforated bg-white px-5 pt-8 pb-6 shadow-[4px_6px_0_var(--color-ink)] md:px-6">
        {/* Tabs: one tap between the things a shop sets. Phone: they share the
            width equally and the labels shrink, so all five fit on 320px. */}
        <div
          role="tablist"
          aria-label={t('setup')}
          className="grid border-2 border-ink"
          style={{ gridTemplateColumns: `repeat(${tabs.length}, minmax(0, 1fr))` }}
        >
          {tabs.map((tabLabel) => (
            <button
              key={tabLabel.id}
              type="button"
              role="tab"
              aria-selected={tab === tabLabel.id}
              onClick={() => openSetup(tabLabel.id)}
              className={`min-h-12 truncate px-1 text-label font-semibold md:text-body ${tab === tabLabel.id ? 'bg-ink text-slip' : 'text-ink'}`}
            >
              {tabLabel.label === 'UPI' ? 'UPI' : t(tabLabel.label)}
            </button>
          ))}
        </div>

        {tab && <h2 className="mt-5 mb-4 text-heading font-bold font-stretch-semi-condensed">{t(TITLES[tab])}</h2>}

        {/* Account works offline too: logging out needs no socket */}
        {!live && tab !== 'account' && tab !== 'language' ? (
          <p className="text-steel-dark">{t('setupOffline')}</p>
        ) : (
          <>
            {tab === 'voice' && <OperatorVoice />}
            {tab === 'menu' && <MenuEditor />}
            {/* key: start the form from the saved values once they arrive */}
            {tab === 'upi' && <ShopSettings key={shopLoaded ? 'loaded' : 'empty'} />}
            {tab === 'smart' && <SmartToggle detailed />}
            {tab === 'account' && <Accounts />}
            {tab === 'language' && <LanguagePicker />}
          </>
        )}

        <button type="button" onClick={close} className="mt-6 min-h-12 w-full border-2 border-ink font-semibold">
          {t('close')}
        </button>
      </div>
    </Sheet>
  )
}
