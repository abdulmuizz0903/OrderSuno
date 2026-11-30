import { CounterEdge } from '../components/CounterEdge'
import { Rail } from '../components/Rail'
import { Slip } from '../components/Slip'
import { Spike } from '../components/Spike'
import { TopBar } from '../components/TopBar'
import { useRailSlips } from '../state/store'

// The main screen: top bar, rail with slips, spike on the right, counter edge at the bottom.
export function CounterPage() {
  const slips = useRailSlips()

  return (
    <div className="flex min-h-dvh flex-col">
      <TopBar />

      {/* Two columns: the rail takes all spare width, the spike keeps its own */}
      <main className="grid flex-1 grid-cols-[1fr_auto] items-start gap-4 pr-6 pb-8">
        <Rail empty={slips.length === 0}>
          {slips.map((slip) => (
            <Slip key={slip.customerId} slip={slip} />
          ))}
        </Rail>
        <Spike />
      </main>

      <CounterEdge />
    </div>
  )
}
