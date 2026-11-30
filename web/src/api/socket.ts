import { setFrameSink } from '../audio/micController'
import { useCounterStore } from '../state/store'
import type { ClientMessage, ServerEvent } from '../types/contract'

// The live connection to the backend (/ws/counter, docs/contract.md).
// Server events go through the same applyEvent door as the mock, mic frames
// go out as binary, and the Pause button becomes { type: 'pause' }.

let ws: WebSocket | null = null
let stopped = false
let retry = 0
let retryTimer: number | undefined

function socketUrl() {
  const scheme = location.protocol === 'https:' ? 'wss' : 'ws'
  return `${scheme}://${location.host}/ws/counter`
}

function send(message: ClientMessage) {
  if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify(message))
}

function connect() {
  const { applyEvent, setConnection, reset } = useCounterStore.getState()
  setConnection('connecting')
  const socket = new WebSocket(socketUrl())
  socket.binaryType = 'arraybuffer'
  ws = socket

  socket.onopen = () => {
    retry = 0
    // The server replays the current slips on connect, so start from clean.
    reset()
    setConnection('open')
    if (useCounterStore.getState().paused) send({ type: 'pause' })
    setFrameSink((frame) => {
      if (socket.readyState === WebSocket.OPEN && !useCounterStore.getState().paused) socket.send(frame)
    })
  }

  socket.onmessage = (e: MessageEvent<string>) => {
    try {
      applyEvent(JSON.parse(e.data) as ServerEvent)
    } catch (err) {
      console.warn('Bad server event', err)
    }
  }

  socket.onclose = () => {
    if (ws === socket) ws = null
    setFrameSink(null)
    useCounterStore.getState().setConnection('closed')
    if (stopped) return
    // Back off 0.5 s, 1 s, 2 s... up to 5 s, then keep trying.
    const delay = Math.min(5000, 500 * 2 ** retry++)
    retryTimer = window.setTimeout(connect, delay)
  }
}

export function startLiveSocket() {
  stopped = false
  connect()

  // Pause / Resume in the top bar → tell the server.
  const unsubscribe = useCounterStore.subscribe((state, previous) => {
    if (state.paused !== previous.paused) send({ type: state.paused ? 'pause' : 'resume' })
  })

  return function stop() {
    stopped = true
    unsubscribe()
    window.clearTimeout(retryTimer)
    ws?.close()
    ws = null
    setFrameSink(null)
  }
}

// ?mock=1 plays the scripted demo story instead of talking to the backend.
export const isMockMode = () => new URLSearchParams(location.search).has('mock')
