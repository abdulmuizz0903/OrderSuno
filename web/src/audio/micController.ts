import { useCounterStore } from '../state/store'
import { openMic, type MicHandle } from './mic'

// One mic for the whole app. Frames go to whoever is plugged in as the sink:
// nobody yet; the live socket plugs itself in during step 4b.

type FrameSink = (frame: ArrayBuffer) => void
let sink: FrameSink | null = null
let handle: MicHandle | null = null

export const stats = { frames: 0 } // for checking: 50 frames per second while on

export function setFrameSink(next: FrameSink | null) {
  sink = next
}

// Speech RMS is small (about 0.01 to 0.3). sqrt spreads it out so quiet
// talk still moves the bars; ×2.2 makes a normal voice reach near the top.
const toLevel = (rms: number) => Math.min(1, Math.sqrt(rms) * 2.2)

export async function startListening() {
  const { setMic, setMicLevel } = useCounterStore.getState()
  if (handle) return
  setMic('starting')
  try {
    handle = await openMic(
      (frame) => {
        stats.frames++
        sink?.(frame)
      },
      (rms) => setMicLevel(toLevel(rms)),
    )
    setMic('on')
  } catch (err) {
    // NotAllowedError = the operator (or the browser) refused permission.
    // Anything else (no mic plugged in, mic busy in another app) is a different fix.
    console.warn('Mic failed to start', err)
    setMic(err instanceof DOMException && err.name === 'NotAllowedError' ? 'denied' : 'failed')
  }
}

export function stopListening() {
  handle?.stop()
  handle = null
  useCounterStore.getState().setMic('off')
  useCounterStore.getState().setMicLevel(0)
}
