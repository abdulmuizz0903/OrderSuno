import { MotionConfig } from 'framer-motion'
import { useEffect } from 'react'
import { startMockServer } from './mock/mockServer'
import { CounterPage } from './pages/CounterPage'

export default function App() {
  // Mock events for now (reload the page to replay). Step 4 swaps in the live socket.
  useEffect(() => startMockServer(), [])

  return (
    // reducedMotion="user": if the phone asks for less motion, Framer drops
    // movement and keeps only fades, everywhere in the app.
    <MotionConfig reducedMotion="user">
      <CounterPage />
    </MotionConfig>
  )
}
