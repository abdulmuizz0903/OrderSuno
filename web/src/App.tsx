import { useEffect, useState } from 'react'
import { startMockServer } from './mock/mockServer'
import { useCounterStore, useRailSlips, useSpikeOrders } from './state/store'

// Temporary debug page for step 1: proves events flow into the store.
// Step 2 replaces this with the real counter screen.
export default function App() {
  const [run, setRun] = useState(0)
  useEffect(() => startMockServer(), [run]) // start on load; the returned stop() cleans up

  const slips = useRailSlips()
  const spike = useSpikeOrders()
  const connection = useCounterStore((s) => s.connection)
  const operatorLine = useCounterStore((s) => s.operatorLine)
  const noiseHigh = useCounterStore((s) => s.noiseHigh)
  const stale = useCounterStore((s) => s.staleOrderIds)
  const latency = useCounterStore((s) => s.latency)

  return (
    <div className="p-6 space-y-4">
      <div className="flex gap-4 items-center flex-wrap">
        <b>Debug: store</b>
        <span>connection: {connection}</span>
        <span>noise: {noiseHigh ? 'HIGH' : 'ok'}</span>
        <span>latency: {latency ? JSON.stringify(latency) : '-'}</span>
        <button className="border border-ink px-3 py-1" onClick={() => setRun((r) => r + 1)}>
          Replay mock
        </button>
      </div>

      <p>operator: {operatorLine ?? '-'}</p>

      <div className="flex gap-4 flex-wrap items-start">
        {slips.map((slip) => (
          <div key={slip.customerId} className="bg-slip p-3 w-64 border border-ink">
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
      </div>

      <p>spike: {spike.map((o) => `${o.customer_id} ₹${o.total} (${o.status})`).join(', ') || '-'}</p>
    </div>
  )
}
