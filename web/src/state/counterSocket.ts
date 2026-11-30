import { setFrameSink } from '../audio/micController'
import { startMockServer } from '../mock/mockServer'
import type { ClientMessage, ServerEvent } from '../types/contract'
import { useCounterStore } from './store'

// The live connection to the server (contract: /ws/counter).
//   Mic frames go up as binary. JSON events come down and go through applyEvent,
//   the same door the mock uses, so no screen knows or cares which one is playing.
//
//   Never connected within 3 s  → demo: play the mock, say so on screen.
//   Was live, then dropped      → reconnecting: keep the slips, retry every 2 s.

const CONNECT_TIMEOUT = 3000
const RETRY_EVERY = 2000

let socket: WebSocket | null = null
let stopMock: (() => void) | null = null
let stopWatchingPause: (() => void) | null = null
let retryTimer: number | undefined

const socketUrl = () =>
  `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/counter`

function send(message: ClientMessage) {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message))
}

export function connectCounter() {
  const store = useCounterStore.getState()
  window.clearTimeout(retryTimer)
  stopMock?.() // "Dobara connect karo" from demo: stop the mock first
  stopMock = null

  const wasLive = store.source === 'live' || store.source === 'reconnecting'
  store.setSource(wasLive ? 'reconnecting' : 'connecting')
  store.setConnection('connecting')

  const ws = new WebSocket(socketUrl())
  ws.binaryType = 'arraybuffer'
  socket = ws
  let opened = false

  // A server that doesn't answer at all would leave us hanging; give up after 3 s.
  const giveUp = window.setTimeout(() => !opened && ws.close(), CONNECT_TIMEOUT)

  ws.onopen = () => {
    opened = true
    window.clearTimeout(giveUp)
    const s = useCounterStore.getState()
    if (!wasLive) s.reset() // first connection: start from a clean counter
    s.setConnection('open')
    s.setSource('live')
    if (s.paused) send({ type: 'pause' })

    // Mic frames → server, as binary, only while not paused
    setFrameSink((frame) => {
      if (ws.readyState === WebSocket.OPEN && !useCounterStore.getState().paused) ws.send(frame)
    })

    // Pause / Resume buttons → contract messages
    stopWatchingPause = useCounterStore.subscribe((now, before) => {
      if (now.paused !== before.paused) send({ type: now.paused ? 'pause' : 'resume' })
    })
  }

  ws.onmessage = (e: MessageEvent) => {
    if (typeof e.data !== 'string') return // the server only sends JSON text
    try {
      useCounterStore.getState().applyEvent(JSON.parse(e.data) as ServerEvent)
    } catch (err) {
      console.warn('Bad message from server', e.data, err)
    }
  }

  ws.onclose = () => {
    window.clearTimeout(giveUp)
    if (socket !== ws) return // we closed it on purpose (newer attempt, or page leaving)
    socket = null
    setFrameSink(null)
    stopWatchingPause?.()
    stopWatchingPause = null
    useCounterStore.getState().setConnection('closed')

    if (opened || wasLive) {
      // Was live: never wipe the operator's slips mid-service. Just keep retrying.
      useCounterStore.getState().setSource('reconnecting')
      retryTimer = window.setTimeout(connectCounter, RETRY_EVERY)
    } else {
      // Never reached the server: play the demo, clearly labelled.
      useCounterStore.getState().setSource('demo')
      stopMock = startMockServer()
    }
  }
}

// For React's effect cleanup (and StrictMode's double start in development).
export function disconnectCounter() {
  window.clearTimeout(retryTimer)
  const ws = socket
  socket = null // so onclose knows this was on purpose
  ws?.close()
  setFrameSink(null)
  stopWatchingPause?.()
  stopWatchingPause = null
  stopMock?.()
  stopMock = null
}
