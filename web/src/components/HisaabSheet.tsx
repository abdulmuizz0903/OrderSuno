import { useEffect, useMemo, useState } from 'react'
import { getHisaab, getOrderHistory, type DaySummary, type OrderRecord } from '../api/auth'
import { formatRupees } from '../lib/format'
import { useT } from '../lib/i18n'
import { khataUrl } from '../lib/view'
import { useCounterStore } from '../state/store'
import type { Order, Unit } from '../types/contract'
import { Sheet } from './Sheet'

const TOP_ITEMS = 5

interface ItemTotal {
  name: string
  unit: Unit
  quantity: number
}

// Today's paid orders → total sales, number of orders, best sellers.
// Worked out here from the orders on this screen: used only when the server's
// records (GET /api/hisaab) can't be read.
function summarise(orders: Order[]) {
  const today = new Date().toDateString()
  const paid = orders.filter((o) => o.status === 'paid' && new Date(o.updated_at).toDateString() === today)

  const byItem = new Map<string, ItemTotal>()
  for (const line of paid.flatMap((o) => o.lines)) {
    // Group by the menu item, not the spelling heard: a flagged "somosa" that was
    // never fixed counts as its suggestion, "Samosa", not as a separate item.
    const name = line.menu_item_id ? line.name : (line.suggestion ?? line.name)
    const key = `${(line.menu_item_id ?? name).toLowerCase()}|${line.unit}`
    const item = byItem.get(key) ?? { name, unit: line.unit, quantity: 0 }
    item.quantity += line.quantity
    byItem.set(key, item)
  }

  return {
    sales: paid.reduce((sum, o) => sum + o.total, 0),
    count: paid.length,
    top: [...byItem.values()].sort((a, b) => b.quantity - a.quantity).slice(0, TOP_ITEMS),
  }
}

// One ruled line of the khata: label on the left, value on the right.
// Each row is exactly one ruling tall (h-9 = 36px), so text sits on the lines.
function Row({ label, value, strong = false }: { label: string; value: string; strong?: boolean }) {
  return (
    <div className="flex h-9 items-end justify-between pb-1">
      <span className={strong ? 'font-bold' : ''}>{label}</span>
      <span className={strong ? 'font-bold' : 'text-steel-dark'}>{value}</span>
    </div>
  )
}

function fromServer(day: DaySummary) {
  return {
    sales: day.total_sales,
    count: day.order_count,
    top: [...day.items].sort((a, b) => b.quantity - a.quantity).slice(0, TOP_ITEMS),
  }
}

const STATUS_LABEL = {
  live: 'stLive',
  confirmed: 'stConfirmed',
  paid: 'stPaid',
  discarded: 'stDiscarded',
} as const satisfies Record<Order['status'], string>

const time = (iso: string) => iso.slice(11, 16)

// Every order today from the database, newest first: when, how much, what
// happened to it and who did it. Survives restarts and counter resets.
function Records({ records }: { records: OrderRecord[] }) {
  const t = useT()
  if (records.length === 0) return null
  return (
    <>
      <p className="h-9 pt-3 font-semibold text-steel-dark">{t('todayOrders')}</p>
      {records.map((r) => {
        const last = r.events.at(-1)
        const items = r.order.lines.map((l) => `${l.quantity} ${l.name}`).join(', ')
        return (
          <div key={r.uid} className="flex min-h-9 items-end justify-between gap-3 pb-1">
            <span className="min-w-0 truncate">
              <span className="text-steel-dark">{time(r.created_at)}</span> {items || '—'}
            </span>
            <span className={`shrink-0 text-right ${r.order.status === 'discarded' ? 'text-steel-dark line-through' : 'font-semibold'}`}>
              {formatRupees(r.order.total)}{' '}
              <span className="text-label font-normal text-steel-dark">
                {t(STATUS_LABEL[r.order.status])}
                {last?.by ? ` · ${last.by}` : ''}
              </span>
            </span>
          </div>
        )
      })}
    </>
  )
}

export function HisaabSheet() {
  const open = useCounterStore((s) => s.hisaabOpen)
  const setOpen = useCounterStore((s) => s.setHisaabOpen)
  const t = useT()
  const orders = useCounterStore((s) => s.orders)
  const live = useCounterStore((s) => s.source === 'live')
  const local = useMemo(() => summarise(Object.values(orders)), [orders])
  const [server, setServer] = useState<{ day: DaySummary; records: OrderRecord[] } | null>(null)

  // Read the day from the database each time the khata opens (and when slips change while open).
  useEffect(() => {
    if (!open || !live) return
    let current = true
    Promise.all([getHisaab(), getOrderHistory()]).then(
      ([day, records]) => current && setServer({ day, records }),
      () => current && setServer(null), // an older server or the fake one: use the screen's orders
    )
    return () => {
      current = false
    }
  }, [open, live, orders])

  const { sales, count, top } = server && live ? fromServer(server.day) : local
  const date = new Date().toLocaleDateString('en-IN', { weekday: 'short', day: 'numeric', month: 'short' })

  return (
    <Sheet open={open} onClose={() => setOpen(false)} label={t('hisaabTitle')}>
      <div className="khata pt-9 pr-4 pb-6 pl-14 md:pr-6 md:pl-16 shadow-[4px_6px_0_var(--color-ink)]">
        {/* Heading written in the khata by hand, like the owner's own book */}
        <p className="font-hand h-9 text-title leading-9 text-carbon">{t('hisaabTitle')}, {date}</p>

        {/* The day's total, big: the one number an owner looks for */}
        <div className="flex h-18 items-end justify-between pb-1">
          <span>{t('totalSales')}</span>
          <span className="text-total font-bold leading-none font-stretch-condensed">{formatRupees(sales)}</span>
        </div>
        <Row label={t('orders')} value={String(count)} />

        {top.length > 0 ? (
          <>
            <p className="h-9 pt-3 font-semibold text-steel-dark">{t('topSold')}</p>
            {top.map((item) => (
              <Row key={`${item.name}|${item.unit}`} label={item.name} value={`${item.quantity} ${item.unit}`} strong />
            ))}
          </>
        ) : (
          <p className="h-9 pt-3 text-steel-dark">{t('noSales')}</p>
        )}

        {server && live && <Records records={server.records} />}

        {/* Earlier days live on their own page: every saved order, day by day */}
        <a
          href={khataUrl()}
          className="mt-6 flex min-h-12 w-full items-center justify-center border-2 border-ink bg-slip font-semibold shadow-[2px_2px_0_var(--color-ink)]"
        >
          {t('pastHisaab')} →
        </a>
        <button
          type="button"
          onClick={() => setOpen(false)}
          className="mt-3 min-h-12 w-full border-2 border-ink font-semibold"
        >
          {t('close')}
        </button>
      </div>
    </Sheet>
  )
}
