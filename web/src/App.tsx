import { useEffect, useState } from 'react'
import { Rail } from './components/Rail'
import { TopBar } from './components/TopBar'
import { startMockServer } from './mock/mockServer'
import { useCounterStore, useRailSlips, useSpikeOrders } from './state/store'

// Work in progress: real top bar and rail, plain debug slips for now.
// The next piece replaces the debug slips with the real Slip.
export default function App() {
  const [run, setRun] = useState(0)
  useEffect(() => startMockServer(), [run]) // start on load; the returned stop() cleans up

  const slips = useRailSlips()
  const spike = useSpikeOrders()
  const operatorLine = useCounterStore((s) => s.operatorLine)
  const noiseHigh = useCounterStore((s) => s.noiseHigh)
  const stale = useCounterStore((s) => s.staleOrderIds)
  const latency = useCounterStore((s) => s.latency)

  return (
    <>
      <TopBar />

      <Rail empty={slips.length === 0}>
        {slips.map((slip) => (
          <div key={slip.customerId} className="bg-slip px-3 pt-5 pb-3 w-64 border border-ink">
            <p>
              <b>{slip.customerId}</b> ({slip.color})
              {slip.order && stale.includes(slip.order.id) && ' STALE'}
            </p>
            {slip.handwriting && (
              <p className="font-hand text-carbon">✍ {slip.handwriting.text}</p>
            )}
            {slip.order?.lines.map((l) => (
              <p key={l.id} className={l.needs_review ? 'text-chili' : ''}>
                {l.quantity} {l.unit === 'kg' || l.unit === 'gram' ? `${l.unit} ` : ''}
                {l.name} {l.modifiers.join(', ')}
                {l.per_unit_modifiers.map((p) => ` (${p.count} ${p.modifiers.join(', ')})`)}
                {' '}= ₹{l.line_total}
                {l.suggestion && ` (${l.suggestion}?)`}
              </p>
            ))}
            {slip.order && <p className="font-bold">₹{slip.order.total}</p>}
          </div>
        ))}
      </Rail>

      <div className="mt-10 p-6 space-y-2 text-label text-steel-dark">
        <p>
          debug: noise {noiseHigh ? 'HIGH' : 'ok'} · latency {latency ? JSON.stringify(latency) : '-'} ·
          operator {operatorLine ?? '-'} · spike{' '}
          {spike.map((o) => `${o.customer_id} ₹${o.total}`).join(', ') || '-'}
        </p>
        <button className="border border-steel-dark px-3 py-1" onClick={() => setRun((r) => r + 1)}>
          Replay mock
        </button>
      </div>
    </>
  )
}
