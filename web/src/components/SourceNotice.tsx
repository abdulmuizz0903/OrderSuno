import { connectCounter } from '../state/counterSocket'
import { useCounterStore } from '../state/store'

// A strip under the top bar that says plainly when the slips are NOT live:
// demo data (server never reached) or a dropped connection being retried.
// When live, it isn't there at all.
export function SourceNotice() {
  const source = useCounterStore((s) => s.source)

  if (source === 'demo') {
    return (
      <div role="status" className="flex items-center gap-4 bg-ink px-6 py-2 text-slip">
        <p className="font-semibold">Demo data chal raha hai. Server se connect nahi hua.</p>
        <button
          type="button"
          onClick={connectCounter}
          className="min-h-12 border-2 border-slip px-4 font-semibold"
        >
          Dobara connect karo
        </button>
      </div>
    )
  }

  if (source === 'reconnecting') {
    return (
      <div role="alert" className="bg-chili px-6 py-3 font-semibold text-white">
        Server se connection toot gaya. Slips safe hain, dobara jod raha hoon…
      </div>
    )
  }

  return null
}
