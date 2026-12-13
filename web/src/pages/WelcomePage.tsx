import { useEffect, useState } from 'react'
import { applyMenuPreset, finishWelcome, getMenuPresets, type MenuPreset } from '../api/counterApi'
import { ArrowRightIcon } from '../components/Icons'
import { PreviewNotice } from '../components/PreviewNotice'
import { LanguagePicker } from '../components/SetupSheet'
import { ShopSettings } from '../components/ShopSettings'
import { useLang, useT, type Phrase } from '../lib/i18n'
import { useAuthStore } from '../state/auth'
import { useCounterStore } from '../state/store'

// The first time on a phone: pick the screen language. The first time for a
// new shop's owner: also pick a ready-made menu and (optionally) the UPI ID,
// then a short "you're ready". Every step can be skipped, and it shows once.

type Step = 'lang' | 'menu' | 'upi' | 'done'

const PRESET_NAME: Record<MenuPreset['id'], Phrase> = {
  'chai-stall': 'presetChaiStall',
  dhaba: 'presetDhaba',
  'south-indian': 'presetSouthIndian',
  chaat: 'presetChaat',
}

export function WelcomePage({ askLanguage, ownerSetup, onDone }: {
  askLanguage: boolean // nobody has picked a language on this phone yet
  ownerSetup: boolean // a brand-new shop's owner: menu, UPI and the tips too
  onDone: () => void
}) {
  const t = useT()
  const lang = useLang((s) => s.lang)
  const setLang = useLang((s) => s.setLang)
  const welcomeDone = useAuthStore((s) => s.welcomeDone)
  const openSetup = useCounterStore((s) => s.openSetup)
  const shopLoaded = useCounterStore((s) => s.shop !== null)

  const steps: Step[] = [
    ...(askLanguage ? (['lang'] as const) : []),
    ...(ownerSetup ? (['menu', 'upi', 'done'] as const) : []),
  ]
  const [index, setIndex] = useState(0)
  const step = steps[Math.min(index, steps.length - 1)]
  const counted: Step[] = steps.filter((s) => s !== 'done') // "Step 2 of 3" leaves out the finish

  // Menu step: the presets, and the one picked (the default menu is the chai stall)
  const [presets, setPresets] = useState<MenuPreset[] | null>(null)
  const [picked, setPicked] = useState<MenuPreset['id']>('chai-stall')
  const [saving, setSaving] = useState(false)
  const [menuFailed, setMenuFailed] = useState(false)
  useEffect(() => {
    if (ownerSetup) getMenuPresets().then(setPresets, () => setPresets([]))
  }, [ownerSetup])

  async function finish(then?: () => void) {
    setLang(lang) // remember this phone's choice, even if they kept the default
    if (ownerSetup) {
      await finishWelcome().catch(() => undefined) // worst case it shows once more
      welcomeDone()
    }
    then?.()
    onDone()
  }

  async function next() {
    if (step === 'lang') setLang(lang)
    if (step === 'menu') {
      setSaving(true)
      setMenuFailed(false)
      try {
        await applyMenuPreset(picked)
      } catch {
        setMenuFailed(true)
        return
      } finally {
        setSaving(false)
      }
    }
    if (index >= steps.length - 1) return void finish()
    setIndex(index + 1)
  }

  const skip = () => (index >= steps.length - 1 || steps[index + 1] === undefined ? void finish() : setIndex(index + 1))

  return (
    <>
    <PreviewNotice />
    <main className="flex min-h-dvh items-start justify-center px-4 py-6 md:items-center md:py-10">
      <section
        aria-labelledby="welcome-title"
        className="perforated w-full max-w-3xl bg-white px-5 pt-9 pb-6 shadow-[4px_6px_0_var(--color-ink)] md:px-8"
      >
        {/* Brand and where you are */}
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="stamped text-title font-bold font-stretch-semi-condensed">OrderSuno</p>
          {step !== 'done' && counted.length > 1 && (
            <p className="font-semibold text-steel-dark">
              {t('wStep', { n: counted.indexOf(step) + 1, total: counted.length })}
            </p>
          )}
        </div>
        {counted.length > 1 && (
          <div aria-hidden="true" className="mt-3 flex gap-1.5">
            {counted.map((s, i) => (
              <span
                key={s}
                className={`h-1.5 flex-1 ${i <= counted.indexOf(step) || step === 'done' ? 'bg-ink' : 'bg-ink/15'}`}
              />
            ))}
          </div>
        )}

        {step === 'lang' && (
          <div className="mt-6">
            <h1 id="welcome-title" className="text-heading font-bold font-stretch-semi-condensed">{t('wLangTitle')}</h1>
            <p className="mt-1 mb-5 max-w-[60ch] text-steel-dark">{t('wLangNote')}</p>
            <LanguagePicker note={false} />
          </div>
        )}

        {step === 'menu' && (
          <div className="mt-6">
            <h1 id="welcome-title" className="text-heading font-bold font-stretch-semi-condensed">{t('wMenuTitle')}</h1>
            <p className="mt-1 mb-5 max-w-[60ch] text-steel-dark">{t('wMenuNote')}</p>
            {presets === null ? (
              <p className="text-steel-dark">…</p>
            ) : (
              <div role="radiogroup" aria-label={t('wMenuTitle')} className="grid gap-3 md:grid-cols-2">
                {presets.map((p) => {
                  const on = picked === p.id
                  return (
                    <button
                      key={p.id}
                      type="button"
                      role="radio"
                      aria-checked={on}
                      onClick={() => setPicked(p.id)}
                      className={[
                        'flex min-h-28 flex-col items-start gap-1 border-2 px-4 py-3 text-left transition-colors',
                        on ? 'border-ink bg-slip shadow-[2px_2px_0_var(--color-ink)]' : 'border-ink/25 bg-white hover:border-ink/60',
                      ].join(' ')}
                    >
                      <span className="flex w-full items-baseline justify-between gap-3">
                        <span className="text-title font-bold">{t(PRESET_NAME[p.id])}</span>
                        <span className="shrink-0 text-label font-semibold text-steel-dark">{t('wItems', { n: p.count })}</span>
                      </span>
                      <span className="text-steel-dark">{p.sample.join(' · ')}…</span>
                    </button>
                  )
                })}
              </div>
            )}
            {menuFailed && <p role="alert" className="mt-3 font-semibold text-chili">{t('wMenuFailed')}</p>}
          </div>
        )}

        {step === 'upi' && (
          <div className="mt-6">
            <h1 id="welcome-title" className="text-heading font-bold font-stretch-semi-condensed">{t('titleUpi')}</h1>
            <p className="mt-1 mb-5 max-w-[60ch] text-steel-dark">{t('wUpiNote')}</p>
            {/* key: start the form from the saved values once they arrive */}
            <ShopSettings key={shopLoaded ? 'loaded' : 'empty'} onSaved={() => setIndex(index + 1)} />
          </div>
        )}

        {step === 'done' && (
          <div className="mt-6">
            <h1 id="welcome-title" className="text-heading font-bold font-stretch-semi-condensed">{t('wDoneTitle')}</h1>
            <ol className="mt-5 flex flex-col gap-4">
              {(['wTip1', 'wTip2', 'wTip3'] as const).map((tip, i) => (
                <li key={tip} className="flex items-start gap-4">
                  <span className="flex size-10 shrink-0 items-center justify-center bg-ink text-title font-bold text-slip">{i + 1}</span>
                  <span className="max-w-[60ch] pt-1.5">{t(tip)}</span>
                </li>
              ))}
            </ol>
            <div className="mt-8 flex flex-col gap-3 md:flex-row-reverse">
              <button type="button" onClick={() => void finish()} className="btn btn-ink btn-lg md:flex-1">
                {t('wOpen')}
                <ArrowRightIcon size={22} />
              </button>
              <button type="button" onClick={() => void finish(() => openSetup('voice'))} className="btn btn-outline btn-lg md:flex-1">
                {t('wRecordVoice')}
              </button>
            </div>
          </div>
        )}

        {step !== 'done' && (
          // Phone: the main button full width on top, Back and Skip under it.
          // Tablet: one row, Back on the left, Skip beside the main button.
          // The UPI step's own button already saves and moves on.
          <div className="mt-8 flex flex-col-reverse gap-2 border-t-2 border-dashed border-ink/20 pt-5 md:flex-row md:items-center md:gap-3">
            <div className="flex items-center justify-between md:flex-1">
              {index > 0 ? (
                <button type="button" onClick={() => setIndex(index - 1)} className="btn btn-quiet">
                  {t('wBack')}
                </button>
              ) : (
                <span />
              )}
              <button type="button" onClick={skip} className="btn btn-quiet">
                {t('wSkip')}
              </button>
            </div>
            {step !== 'upi' && (
              <button type="button" onClick={() => void next()} disabled={saving} className="btn btn-ink w-full md:w-auto md:min-w-36">
                {t('wNext')}
                <ArrowRightIcon size={20} />
              </button>
            )}
          </div>
        )}
      </section>
    </main>
    </>
  )
}
