import { MotionConfig } from 'framer-motion'
import { useEffect } from 'react'
import { startLiveSocket, isMockMode } from './api/socket'
import { startMockServer } from './mock/mockServer'
import { CounterPage } from './pages/CounterPage'
import { connectCounter, disconnectCounter } from './state/counterSocket'

export default function App() {
  // Try the real server; if it can't be reached, the socket falls back to the demo.
  useEffect(() => {
    connectCounter()
    return disconnectCounter
  }, [])
  // Live backend by default; ?mock=1 replays the scripted story (reload to replay).
  useEffect(() => (isMockMode() ? startMockServer() : startLiveSocket()), [])

  return (
    // reducedMotion="user": if the phone asks for less motion, Framer drops
    // movement and keeps only fades, everywhere in the app.
    <MotionConfig reducedMotion="user">
      <CounterPage />
    </MotionConfig>
  )
}
