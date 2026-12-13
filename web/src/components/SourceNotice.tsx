import { useState } from 'react'
import { isKitchen } from '../lib/view'
import { connectCounter } from '../state/counterSocket'
import { useIsOwner } from '../state/auth'
import { useCounterStore } from '../state/store'

// A strip under the top bar for the few things the operator must know:
// the server can't be reached, the connection dropped, or the operator's
// voice isn't recorded yet. When all is well, it isn't there at all.
export function SourceNotice() {
  const source = useCounterStore((s) => s.source)
  const enrolled = useCounterStore((s) => s.operatorEnrolled)
  const isOwner = useIsOwner() // only the owner can record it
  const openSetup = useCounterStore((s) => s.openSetup)
  const [voiceLater, setVoiceLater] = useState(false)

  if (source === 'offline') {
    return (
      <div role="status" className="flex items-center justify-between gap-3 bg-ink px-4 py-2 text-slip md:justify-start md:gap-4 md:px-6">
        {/* Shorter words on a phone, so the strip stays one line */}
        <p className="font-semibold">
          <span className="md:hidden">Server nahi mila.</span>
          <span className="hidden md:inline">Server se connect nahi hua. Har 2 second mein dobara koshish kar raha hoon.</span>
        </p>
        <button type="button" onClick={connectCounter} className="min-h-12 shrink-0 border-2 border-slip px-4 font-semibold">
          <span className="md:hidden">Dobara</span>
          <span className="hidden md:inline">Abhi try karo</span>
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

  // Live, but nobody has recorded the operator's voice: their questions would
  // become a customer slip of their own. A gentle nudge, not a wall.
  if (source === 'live' && enrolled === false && !voiceLater && !isKitchen && isOwner) {
    return (
      <div role="status" className="flex flex-wrap items-center gap-x-4 gap-y-2 bg-slip px-4 py-2 md:px-6">
        <p className="min-w-48 flex-1 font-semibold">
          <span className="md:hidden">Pehle apni awaaz record karein.</span>
          <span className="hidden md:inline">Pehle apni awaaz record karein, taaki aapke sawaal customer ki slip na banein.</span>
        </p>
        <div className="flex shrink-0 gap-2">
          <button type="button" onClick={() => openSetup('voice')} className="min-h-12 bg-ink px-4 font-semibold text-slip">
            Record karo
          </button>
          <button type="button" onClick={() => setVoiceLater(true)} className="min-h-12 px-3 font-semibold text-steel-dark">
            Baad mein
          </button>
        </div>
      </div>
    )
  }

  return null
}