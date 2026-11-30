import { CounterEdge } from '../components/CounterEdge'
import { Rail } from '../components/Rail'
import { Slip } from '../components/Slip'
import { TopBar } from '../components/TopBar'
import { useRailSlips } from '../state/store'

// The main screen: top bar, rail with slips, and the counter edge at the
// bottom with your last line and the bill spike standing on it.
export function CounterPage() {
  const slips = useRailSlips()

  return (
    <div className="flex min-h-dvh flex-col">
      <TopBar />

      {/* flex-1 pushes the counter edge to the bottom of the screen */}
      <main className="flex-1 pb-8">
        <Rail empty={slips.length === 0}>
          {slips.map((slip) => (
            <Slip key={slip.customerId} slip={slip} />
          ))}
        </Rail>
      </main>

      <CounterEdge />
    </div>
  )
}
