import QRCode from 'qrcode'
import { useEffect, useState } from 'react'
import { payAndTear } from '../lib/billing'
import { formatDetails, formatQuantity, formatRupees } from '../lib/format'
import { useT } from '../lib/i18n'
import { billQr, useShopDetails } from '../lib/upi'
import { useCounterStore } from '../state/store'
import type { Order } from '../types/contract'
import { Sheet } from './Sheet'

// The UPI QR as an SVG, drawn in our ink colour.
export function UpiQr({ link }: { link: string }) {
  const [svg, setSvg] = useState('')
  useEffect(() => {
    const ink = getComputedStyle(document.documentElement).getPropertyValue('--color-ink').trim()
    // errorCorrectionLevel M: still scans with a smudge or glare on the screen
    QRCode.toString(link, { type: 'svg', margin: 1, errorCorrectionLevel: 'M', color: { dark: ink, light: '#0000' } })
      .then(setSvg)
  }, [link])
  // The SVG comes from the qrcode library, built from our own link, so it's safe to insert.
  return <div aria-hidden="true" className="size-56" dangerouslySetInnerHTML={{ __html: svg }} />
}

function Receipt({ order }: { order: Order }) {
  const closeBill = useCounterStore((s) => s.closeBill)
  const shop = useCounterStore((s) => s.shop)
  const { upiId, shopName } = useShopDetails()
  const qr = billQr(order, shop)
  const t = useT()

  return (
    <div className="perforated bg-white px-6 pt-8 pb-6 shadow-[4px_6px_0_var(--color-ink)]">
      <div className="grid gap-x-10 gap-y-6 md:grid-cols-[1fr_auto]">
        {/* Left: the printed bill */}
        <div>
          <p className="text-title font-bold">{shopName}</p>
          <p className="text-steel-dark">
            {t('billNo', { n: order.id.replace(/\D/g, ''), c: order.customer_id })}
          </p>

          <ul className="mt-4 grid grid-cols-[auto_1fr_auto] gap-x-3 gap-y-2 border-t-2 border-dashed border-ink/40 pt-4">
            {order.lines.map((line) => (
              <li key={line.id} className="col-span-3 grid grid-cols-subgrid items-baseline">
                <span className="text-right font-bold">{formatQuantity(line)}</span>
                <span>
                  {/* Shouldn't happen (confirm waits for these), but never print a guess as fact */}
                  <span className={`font-semibold ${line.needs_review ? 'text-chili' : ''}`}>
                    {line.needs_review && '? '}
                    {line.name}
                  </span>
                  {formatDetails(line) && <span className="block text-steel-dark">{formatDetails(line)}</span>}
                </span>
                <span className="text-right">{formatRupees(line.line_total)}</span>
              </li>
            ))}
          </ul>

          <div className="mt-4 flex items-baseline justify-between border-t-2 border-dashed border-ink/40 pt-2">
            <span>{t('total')}</span>
            <span className="text-total font-bold leading-none font-stretch-condensed">
              {formatRupees(order.total)}
            </span>
          </div>
        </div>

        {/* Right: scan to pay. On a phone it comes first: the customer scans it. */}
        <div className="order-first flex flex-col items-center gap-2 md:order-none">
          <UpiQr link={qr.content} />
          <p className="font-semibold">{t('scanPay', { amount: formatRupees(order.total) })}</p>
          {/* Small and honest: a demo QR says so, a real one shows where the money goes */}
          <p className="text-label text-steel-dark">{qr.isDemo ? 'Demo QR' : upiId}</p>
        </div>
      </div>

      <div className="mt-6 flex flex-col gap-2">
        {/* autoFocus: the keyboard (or a switch) lands on the main action */}
        <button
          type="button"
          autoFocus
          onClick={() => payAndTear(order.id)}
          className="min-h-14 w-full bg-ink text-title font-bold text-slip"
        >
          {t('paid')}
        </button>
        <button type="button" onClick={closeBill} className="min-h-12 w-full font-semibold text-steel-dark">
          {t('later')}
        </button>
      </div>
    </div>
  )
}

// Slides up over the counter when an order is confirmed.
export function BillSheet() {
  const order = useCounterStore((s) => (s.billOrderId ? s.orders[s.billOrderId] : undefined))
  const closeBill = useCounterStore((s) => s.closeBill)

  // Closing (tap outside, Escape) is the same as "Baad mein"
  return (
    <Sheet open={!!order} onClose={closeBill} label={order ? `Bill for ${order.customer_id}` : 'Bill'}>
      {order && <Receipt order={order} />}
    </Sheet>
  )
}
