import { useEffect, useMemo, useState } from 'react'
import {
  getHisaab,
  getHisaabDays,
  getOrderHistory,
  type DayRow,
  type DaySummary,
  type OrderRecord,
} from '../api/auth'
import { ArrowLeftIcon, ChevronLeftIcon, ChevronRightIcon } from '../components/Icons'
import { PreviewNotice } from '../components/PreviewNotice'
import { PushButton } from '../components/PushButton'
import { formatRupees } from '../lib/format'
import { useLang, useT, type Phrase } from '../lib/i18n'
import { counterUrl } from '../lib/view'
import type { Order } from '../types/contract'

// Past accounts (?view=khata): the shop's book, one day at a time.
// Every order is saved in the server's database the moment it changes, so this
// survives restarts and counter resets. Pick a day on the left (or the date
// box), see that day's sales, what sold, and every order with who handled it.

type Status = Order['status']
type Filter = Status | 'all'

const STATUS_LABEL: Record<Status, Phrase> = {
  live: 'stLive',
  confirmed: 'stConfirmed',
  paid: 'stPaid',
  discarded: 'stDiscarded',
}
const FILTERS: Filter[] = ['all', 'paid', 'confirmed', 'live', 'discarded']

// Dates as the server keeps them: YYYY-MM-DD in the shop's local time.
function isoDay(d: Date) {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`
}
const TODAY = isoDay(new Date())
const YESTERDAY = isoDay(new Date(Date.now() - 86_400_000))

function initialDay() {
  const asked = new URLSearchParams(window.location.search).get('date')
  return asked && /^\d{4}-\d{2}-\d{2}$/.test(asked) ? asked : TODAY
}

const time = (iso: string | null) => (iso ? iso.slice(11, 16) : '')
const itemsText = (o: Order) => o.lines.map((l) => `${l.quantity} ${l.name}`).join(', ')

function useDayName() {
  const t = useT()
  const lang = useLang((s) => s.lang)
  const locale = lang === 'hinglish' || lang === 'en' ? 'en-IN' : `${lang}-IN`
  return (day: string, long = false) => {
    if (day === TODAY) return t('today')
    if (day === YESTERDAY) return t('yesterday')
    return new Date(`${day}T12:00:00`).toLocaleDateString(locale, {
      weekday: 'short',
      day: 'numeric',
      month: 'short',
      year: long ? 'numeric' : undefined,
    })
  }
}

// The day's orders as a spreadsheet file, for the accountant or Excel.
function downloadCsv(day: string, records: OrderRecord[]) {
  const cell = (v: string | number) => `"${String(v).replace(/"/g, '""')}"`
  const rows = [
    ['Date', 'Opened', 'Paid', 'Order', 'Customer', 'Items', 'Total', 'Status', 'By'],
    ...records.map((r) => [
      day,
      time(r.created_at),
      time(r.paid_at),
      r.order.id,
      r.order.customer_id,
      itemsText(r.order),
      r.order.total,
      r.order.status,
      r.events.at(-1)?.by ?? '',
    ]),
  ]
  // The BOM makes Excel read Hindi and other scripts correctly.
  const csv = '﻿' + rows.map((row) => row.map(cell).join(',')).join('\r\n')
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
  const a = Object.assign(document.createElement('a'), { href: url, download: `ordersuno-${day}.csv` })
  a.click()
  URL.revokeObjectURL(url)
}

export function KhataPage() {
  const t = useT()
  const dayName = useDayName()
  const [days, setDays] = useState<DayRow[] | null>(null)
  const [day, setDay] = useState(initialDay)
  // What was loaded, and for which day: a day still loading shows "…".
  const [loaded, setLoaded] = useState<{ day: string; summary: DaySummary; records: OrderRecord[] } | null>(null)
  const [filter, setFilter] = useState<Filter>('all')
  const [failed, setFailed] = useState(false)
  const summary = loaded?.day === day ? loaded.summary : null
  const records = loaded?.day === day ? loaded.records : null

  useEffect(() => {
    getHisaabDays().then(setDays, () => setFailed(true))
  }, [])

  // Load the chosen day, and keep the address in step so it can be bookmarked or shared.
  useEffect(() => {
    let current = true
    Promise.all([getHisaab(day), getOrderHistory(day, 1000)]).then(
      ([s, r]) => {
        if (!current) return
        setLoaded({ day, summary: s, records: r })
        setFailed(false)
      },
      () => current && setFailed(true),
    )
    window.history.replaceState(null, '', `?view=khata&date=${day}`)
    return () => {
      current = false
    }
  }, [day])

  // The arrows step through days that have records, not empty calendar days.
  const recordDays = useMemo(() => (days ?? []).map((d) => d.date), [days])
  const older = recordDays.find((d) => d < day)
  const newer = [...recordDays].reverse().find((d) => d > day)

  const shown = useMemo(
    () => (records ?? []).filter((r) => filter === 'all' || r.order.status === filter),
    [records, filter],
  )
  const counts = useMemo(() => {
    const c: Record<Filter, number> = { all: 0, live: 0, confirmed: 0, paid: 0, discarded: 0 }
    for (const r of records ?? []) {
      c.all += 1
      c[r.order.status] += 1
    }
    return c
  }, [records])

  return (
    <div className="min-h-dvh">
      <PreviewNotice />
      <header className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 md:px-6">
        <a
          href={counterUrl()}
          className="btn btn-steel px-4"
        >
          <ArrowLeftIcon size={20} />
          {t('backToCounter')}
        </a>
        <h1 className="stamped text-title font-bold font-stretch-semi-condensed text-steel-dark">
          OrderSuno · {t('pastHisaab')}
        </h1>
      </header>

      {failed && (
        <p role="alert" className="mx-4 mb-3 border-2 border-chili bg-white/60 px-4 py-3 font-medium text-chili md:mx-6">
          {t('loadFailed')}
        </p>
      )}

      <div className="grid gap-4 px-4 pb-8 md:grid-cols-[17rem_1fr] md:gap-6 md:px-6">
        {/* The days: a strip you swipe on a phone, a list down the side on a tablet */}
        <nav aria-label={t('allDays')} className="min-w-0">
          <p className="mb-2 font-semibold text-steel-dark">{t('allDays')}</p>
          {days && days.length === 0 && <p className="text-steel-dark">{t('noDays')}</p>}
          <ul className="flex gap-2 overflow-x-auto pb-2 md:flex-col md:overflow-visible md:pb-0">
            {(days ?? []).map((d) => {
              const active = d.date === day
              return (
                <li key={d.date} className="shrink-0">
                  <button
                    type="button"
                    onClick={() => setDay(d.date)}
                    aria-current={active ? 'date' : undefined}
                    className={[
                      'flex min-h-12 w-full items-center justify-between gap-4 border-2 px-3 py-2 text-left transition-colors',
                      active
                        ? 'border-ink bg-slip shadow-[2px_2px_0_var(--color-ink)]'
                        : 'border-steel-deep bg-white/30 hover:bg-white/60',
                    ].join(' ')}
                  >
                    <span className="whitespace-nowrap font-semibold">{dayName(d.date)}</span>
                    <span className="whitespace-nowrap text-right">
                      <span className="font-bold">{formatRupees(d.sales)}</span>
                      <span className="block text-label text-steel-dark">
                        {d.paid} {t('stPaid')}
                        {d.discarded ? ` · ${d.discarded} ${t('stDiscarded')}` : ''}
                      </span>
                    </span>
                  </button>
                </li>
              )
            })}
          </ul>
        </nav>

        <main className="khata min-w-0 pt-6 pr-4 pb-6 pl-14 shadow-[4px_6px_0_var(--color-ink)] md:pr-6 md:pl-16">
          {/* Which day, with arrows and a calendar box to jump anywhere */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h2 className="font-hand text-title text-carbon">{dayName(day, true)}</h2>
            <div className="flex items-center gap-2">
              <PushButton
                onClick={() => older && setDay(older)}
                disabled={!older}
                aria-label={t('prevDay')}
                className="w-12 px-0!"
              >
                <ChevronLeftIcon />
              </PushButton>
              <label className="sr-only" htmlFor="khata-date">
                {t('pickDay')}
              </label>
              <input
                id="khata-date"
                type="date"
                value={day}
                max={TODAY}
                onChange={(e) => e.target.value && setDay(e.target.value)}
                className="min-h-12 border-2 border-ink bg-white/60 px-2 font-semibold"
              />
              <PushButton
                onClick={() => newer && setDay(newer)}
                disabled={!newer}
                aria-label={t('nextDay')}
                className="w-12 px-0!"
              >
                <ChevronRightIcon />
              </PushButton>
            </div>
          </div>

          {/* The numbers an owner checks first */}
          <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 md:grid-cols-4">
            <Stat label={t('totalSales')} value={summary ? formatRupees(summary.total_sales) : '…'} big />
            <Stat label={t('paidBills')} value={summary ? String(summary.order_count) : '…'} />
            <Stat
              label={t('avgBill')}
              value={summary ? formatRupees(summary.average_order ?? 0) : '…'}
            />
            <Stat label={t('stDiscarded')} value={records ? String(counts.discarded) : '…'} />
          </dl>

          {summary && summary.items.length > 0 && (
            <section className="mt-6">
              <h3 className="mb-1 font-semibold text-steel-dark">{t('itemsSold')}</h3>
              <ul>
                {summary.items.map((item) => (
                  <li key={`${item.name}|${item.unit}`} className="flex h-9 items-end justify-between gap-3 pb-1">
                    <span className="truncate font-semibold">{item.name}</span>
                    <span className="shrink-0 text-steel-dark">
                      {item.quantity} {item.unit} · <span className="font-semibold text-ink">{formatRupees(item.sales)}</span>
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          )}

          <section className="mt-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h3 className="font-semibold text-steel-dark">{t('allOrders')}</h3>
              <PushButton
                onClick={() => records && downloadCsv(day, records)}
                disabled={!records || records.length === 0}
                className="px-3"
              >
                {t('downloadCsv')}
              </PushButton>
            </div>

            {/* Status filter, with how many of each */}
            <div role="group" aria-label={t('colStatus')} className="mt-3 flex flex-wrap gap-2">
              {FILTERS.map((f) => (
                <button
                  key={f}
                  type="button"
                  aria-pressed={filter === f}
                  onClick={() => setFilter(f)}
                  className={[
                    'btn px-3',
                    filter === f ? 'border-ink bg-ink text-slip' : 'border-steel-deep bg-white/40 hover:bg-white/80',
                  ].join(' ')}
                >
                  {f === 'all' ? t('filterAll') : t(STATUS_LABEL[f])} {counts[f]}
                </button>
              ))}
            </div>

            {records && records.length === 0 && <p className="mt-4 text-steel-dark">{t('noOrdersDay')}</p>}
            {records === null && !failed && <p className="mt-4 text-steel-dark">…</p>}

            {/* Phone: one stacked row per order, nothing cut off */}
            {shown.length > 0 && (
              <ul className="mt-3 md:hidden">
                {shown.map((r) => {
                  const dropped = r.order.status === 'discarded'
                  return (
                    <li key={r.uid} className="border-b border-steel-deep/50 py-2">
                      <div className="flex items-center justify-between gap-3">
                        <span>
                          <span className="text-steel-dark">{time(r.created_at)}</span>{' '}
                          <span className="font-semibold">{r.order.customer_id}</span>
                        </span>
                        <span className={`font-bold ${dropped ? 'text-steel-dark line-through' : ''}`}>
                          {formatRupees(r.order.total)}
                        </span>
                      </div>
                      <p className={dropped ? 'text-steel-dark line-through' : ''}>{itemsText(r.order) || '—'}</p>
                      <div className="mt-1 flex items-center gap-2 text-label text-steel-dark">
                        <StatusTag status={r.order.status} />
                        {r.events.at(-1)?.by && <span>{r.events.at(-1)?.by}</span>}
                      </div>
                    </li>
                  )
                })}
              </ul>
            )}

            {/* Tablet and up: a proper table */}
            {shown.length > 0 && (
              <div className="mt-3 hidden overflow-x-auto md:block">
                <table className="w-full min-w-[34rem] border-collapse text-left">
                  <thead>
                    <tr className="border-b-2 border-ink text-label text-steel-dark">
                      <th className="py-2 pr-3 font-semibold">{t('colTime')}</th>
                      <th className="py-2 pr-3 font-semibold">{t('colCustomer')}</th>
                      <th className="py-2 pr-3 font-semibold">{t('colItems')}</th>
                      <th className="py-2 pr-3 text-right font-semibold">{t('total')}</th>
                      <th className="py-2 pr-3 font-semibold">{t('colStatus')}</th>
                      <th className="py-2 font-semibold">{t('colBy')}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {shown.map((r) => {
                      const dropped = r.order.status === 'discarded'
                      return (
                        <tr key={r.uid} className="border-b border-steel-deep/50 align-top">
                          <td className="py-2 pr-3 whitespace-nowrap text-steel-dark">{time(r.created_at)}</td>
                          <td className="py-2 pr-3 whitespace-nowrap font-semibold">{r.order.customer_id}</td>
                          <td className={`py-2 pr-3 ${dropped ? 'text-steel-dark line-through' : ''}`}>
                            {itemsText(r.order) || '—'}
                          </td>
                          <td className={`py-2 pr-3 text-right whitespace-nowrap font-bold ${dropped ? 'text-steel-dark line-through' : ''}`}>
                            {formatRupees(r.order.total)}
                          </td>
                          <td className="py-2 pr-3 whitespace-nowrap">
                            <StatusTag status={r.order.status} />
                          </td>
                          <td className="py-2 whitespace-nowrap text-steel-dark">{r.events.at(-1)?.by ?? '—'}</td>
                        </tr>
                      )
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </main>
      </div>
    </div>
  )
}

function Stat({ label, value, big = false }: { label: string; value: string; big?: boolean }) {
  return (
    <div className="min-w-0">
      <dt className="text-label text-steel-dark">{label}</dt>
      <dd className={big ? 'text-total font-bold leading-none font-stretch-condensed' : 'text-title font-bold'}>
        {value}
      </dd>
    </div>
  )
}

const TAG_STYLE: Record<Status, string> = {
  paid: 'border-parrot text-parrot',
  confirmed: 'border-carbon text-carbon',
  live: 'border-marigold text-ink',
  discarded: 'border-steel-deep text-steel-dark',
}

function StatusTag({ status }: { status: Status }) {
  const t = useT()
  return (
    <span className={`inline-block border-2 px-2 text-label font-semibold ${TAG_STYLE[status]}`}>
      {t(STATUS_LABEL[status])}
    </span>
  )
}
