import { useState } from 'react'
import { saveShop } from '../api/counterApi'
import { formatRupees } from '../lib/format'
import { useT } from '../lib/i18n'
import { billQr } from '../lib/upi'
import { useCounterStore, type Shop } from '../state/store'
import type { Order } from '../types/contract'
import { UpiQr } from './BillSheet'

// Same rule as the server: name@handle.
const VPA = /^[A-Za-z0-9._-]{2,256}@[A-Za-z][A-Za-z0-9.-]{1,64}$/

// A ₹1 order, only to draw the test QR.
const TEST_ORDER: Order = {
  id: 'o0',
  customer_id: 'C0',
  color: 'marigold',
  lines: [],
  total: 1,
  status: 'confirmed',
  language: 'english',
  heard: [],
  updated_at: new Date(0).toISOString(),
}

const field = 'min-h-12 w-full border-2 border-ink/50 bg-white px-3 focus:border-ink'

// Setup → UPI: where the bill's money goes. Every bill's QR is built from
// this UPI ID plus that bill's exact total, so the customer's app opens filled in.
// onSaved: the welcome flow, where the one button saves and moves on.
export function ShopSettings({ onSaved }: { onSaved?: () => void } = {}) {
  const t = useT()
  const saved = useCounterStore((s) => s.shop)
  const [vpa, setVpa] = useState(saved?.upi_vpa ?? '')
  const [name, setName] = useState(saved?.shop_name ?? 'OrderSuno')
  const [status, setStatus] = useState<{ ok: boolean; text: string } | null>(null)
  const [saving, setSaving] = useState(false)

  const draft: Shop = { upi_vpa: vpa.trim(), shop_name: name.trim() || 'OrderSuno' }
  const vpaOk = draft.upi_vpa === '' || VPA.test(draft.upi_vpa)
  const test = billQr(TEST_ORDER, draft)

  async function save() {
    if (!vpaOk) {
      setStatus({ ok: false, text: t('upiBadFormat') })
      return
    }
    setSaving(true)
    try {
      const result = await saveShop(draft)
      setStatus({ ok: true, text: result.upi_vpa ? t('upiSavedReal') : t('upiSavedDemo') })
      onSaved?.()
    } catch (err) {
      setStatus({ ok: false, text: (err as Error).message })
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="grid gap-6 md:grid-cols-[1fr_auto]">
      <div className="flex flex-col gap-4">
        <label className="flex flex-col gap-1">
          <span className="font-semibold">UPI ID</span>
          <input
            value={vpa}
            onChange={(e) => setVpa(e.target.value)}
            placeholder="yourshop@okaxis"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            aria-invalid={!vpaOk}
            className={`${field} ${vpaOk ? '' : 'border-chili'}`}
          />
          <span className="text-label text-steel-dark">{t('upiEmptyHint')}</span>
        </label>

        <label className="flex flex-col gap-1">
          <span className="font-semibold">{t('shopName')}</span>
          <input value={name} onChange={(e) => setName(e.target.value)} maxLength={60} className={field} />
          <span className="text-label text-steel-dark">{t('shopNameHint')}</span>
        </label>

        <button
          type="button"
          onClick={() => void save()}
          disabled={saving}
          className="btn btn-ink btn-lg"
        >
          {saving ? t('saving') : onSaved ? t('saveNext') : t('save')}
        </button>

        {status && (
          <p role="alert" className={`font-semibold ${status.ok ? 'text-parrot' : 'text-chili'}`}>
            {status.text}
          </p>
        )}
      </div>

      {/* Scan this with your own phone before the first real bill */}
      <div className="flex flex-col items-center gap-2">
        <UpiQr link={test.content} />
        <p className="font-semibold">{t('testQr', { amount: formatRupees(TEST_ORDER.total) })}</p>
        <p className="max-w-56 text-center text-label text-steel-dark">
          {test.isDemo ? t('demoQrNote') : t('realQrNote')}
        </p>
      </div>
    </div>
  )
}
