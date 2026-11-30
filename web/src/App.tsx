import { MotionConfig } from 'framer-motion'
import { useEffect } from 'react'
import { CounterPage } from './pages/CounterPage'
import { connectCounter, disconnectCounter } from './state/counterSocket'

export default function App() {
  // Connect to the server; if it can't be reached, the socket keeps retrying.
  useEffect(() => {
    connectCounter()
    return disconnectCounter
  }, [])

  return (
    // reducedMotion="user": if the phone asks for less motion, Framer drops
    // movement and keeps only fades, everywhere in the app.
    <MotionConfig reducedMotion="user">
      <CounterPage />
    </MotionConfig>
  )
}
