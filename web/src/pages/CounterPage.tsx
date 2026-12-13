import { BillSheet } from '../components/BillSheet'
import { CounterEdge } from '../components/CounterEdge'
import { HisaabSheet } from '../components/HisaabSheet'
import { Rail } from '../components/Rail'
import { SetupSheet } from '../components/SetupSheet'
import { PreviewNotice } from '../components/PreviewNotice'
import { SourceNotice } from '../components/SourceNotice'
import { TopBar } from '../components/TopBar'
import { isKitchen } from '../lib/view'
import { useRailSlips } from '../state/store'

// The main screen: top bar, rail with slips, and the counter edge at the
// bottom with your last line and the bill spike standing on it.
export function CounterPage() {
  const slips = useRailSlips()

  return (
    // h-dvh + overflow-hidden: the page itself never scrolls, so the top bar,
    // the counter edge and the spike stay put. Only the rail scrolls, inside.
    <div className="flex h-dvh flex-col overflow-hidden">
      <TopBar />
      <PreviewNotice />
      <SourceNotice />

      {/* min-h-0 lets this middle part shrink to the space left between the bars */}
      <main className="relative flex min-h-0 flex-1 flex-col">
        <Rail slips={slips} />
      </main>

      {/* The kitchen only reads slips: no operator line, spike, bill or setup */}
      {!isKitchen && (
        <>
          <CounterEdge />
          <BillSheet />
          <HisaabSheet />
          <SetupSheet />
        </>
      )}
    </div>
  )
}