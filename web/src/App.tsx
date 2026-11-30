import { MotionConfig } from 'framer-motion'
import { useEffect } from 'react'
import { startLiveSocket, isMockMode } from './api/socket'
import { startMockServer } from './mock/mockServer'
import { CounterPage } from './pages/CounterPage'

export default function App() {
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
