import { AnimatePresence, motion } from 'framer-motion'
import QRCode from 'qrcode'
import { useEffect, useState } from 'react'
import { payAndTear } from '../lib/billing'
import { formatDetails, formatQuantity, formatRupees } from '../lib/format'
import { billQr, shopName, upiId } from '../lib/upi'
import { useCounterStore } from '../state/store'
import type { Order } from '../types/contract'

// The UPI QR as an SVG, drawn in our ink colour.
function UpiQr({ link }: { link: string }) {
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
  const qr = billQr(order)

  return (
    <div className="perforated bg-white px-6 pt-8 pb-6 shadow-[4px_6px_0_var(--color-ink)]">
      <div className="grid gap-x-10 gap-y-6 md:grid-cols-[1fr_auto]">
        {/* Left: the printed bill */}
        <div>
          <p className="text-title font-bold">{shopName}</p>
          <p className="text-steel-dark">
            Bill no. {order.id.replace(/\D/g, '')}, {order.customer_id}
          </p>

          <ul className="mt-4 grid grid-cols-[auto_1fr_auto] gap-x-3 gap-y-2 border-t-2 border-dashed border-ink/40 pt-4">
            {order.lines.map((line) => (
              <li key={line.id} className="col-span-3 grid grid-cols-subgrid items-baseline">
                <span className="text-right font-bold">{formatQuantity(line)}</span>
                <span>
                  <span className="font-semibold">{line.name}</span>
                  {formatDetails(line) && <span className="block text-steel-dark">{formatDetails(line)}</span>}
                </span>
                <span className="text-right">{formatRupees(line.line_total)}</span>
              </li>
            ))}
          </ul>

          <div className="mt-4 flex items-baseline justify-between border-t-2 border-dashed border-ink/40 pt-2">
            <span>Total</span>
            <span className="text-total font-bold leading-none font-stretch-condensed">
              {formatRupees(order.total)}
            </span>
          </div>
        </div>

        {/* Right: scan to pay */}
        <div className="flex flex-col items-center gap-2">
          <UpiQr link={qr.content} />
          <p className="font-semibold">Scan karke {formatRupees(order.total)} pay karein</p>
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
          Paid
        </button>
        <button type="button" onClick={closeBill} className="min-h-12 w-full font-semibold text-steel-dark">
          Baad mein
        </button>
      </div>
    </div>
  )
}

// Slides up over the counter when an order is confirmed.
export function BillSheet() {
  const order = useCounterStore((s) => (s.billOrderId ? s.orders[s.billOrderId] : undefined))
  const closeBill = useCounterStore((s) => s.closeBill)

  // Escape closes it, like "Baad mein"
  useEffect(() => {
    if (!order) return
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && closeBill()
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [order, closeBill])

  return (
    <AnimatePresence>
      {order && (
        <>
          {/* Dim the counter behind; tapping it is "Baad mein" */}
          <motion.div
            key="shade"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={closeBill}
            className="fixed inset-0 z-50 bg-ink/45"
          />
          <motion.section
            key="sheet"
            role="dialog"
            aria-modal="true"
            aria-label={`Bill for ${order.customer_id}`}
            // Slides up from below the screen, settles with a small spring
            initial={{ y: '100%' }}
            animate={{ y: 0 }}
            exit={{ y: '100%' }}
            transition={{ type: 'spring', stiffness: 380, damping: 34 }}
            className="fixed inset-x-0 bottom-0 z-50 mx-auto w-full max-w-3xl px-4 pb-4"
          >
            <Receipt order={order} />
          </motion.section>
        </>
      )}
    </AnimatePresence>
  )
}
