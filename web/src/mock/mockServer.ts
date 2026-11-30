import { useCounterStore } from '../state/store'
import { demoScript, type ScriptedEvent } from './script'

// Plays a scripted event list into the store with its original timing.
// Returns a stop function. `speed: 2` plays twice as fast.
export function startMockServer(script: ScriptedEvent[] = demoScript, speed = 1) {
  const { applyEvent, setConnection, reset } = useCounterStore.getState()

  reset()
  setConnection('open')

  const timers = script.map(({ at, event }) =>
    window.setTimeout(() => applyEvent(event), at / speed),
  )

  return function stop() {
    timers.forEach((t) => window.clearTimeout(t))
    useCounterStore.getState().setConnection('closed')
  }
}
