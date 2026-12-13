import { MotionConfig } from 'framer-motion'
import { useEffect } from 'react'
import { checkAuth } from './api/auth'
import { CounterPage } from './pages/CounterPage'
import { LoginPage } from './pages/LoginPage'
import { useAuthStore } from './state/auth'
import { connectCounter, disconnectCounter } from './state/counterSocket'

export default function App() {
  const phase = useAuthStore((s) => s.phase)
  const userId = useAuthStore((s) => s.user?.id)

  // First: who is on this screen?
  useEffect(() => {
    void checkAuth()
  }, [])

  // Then connect, once logged in. If it can't be reached, the socket keeps retrying.
  // A new login (another user) reconnects, so the server sees the new cookie.
  const canConnect = phase === 'in' || phase === 'open'
  useEffect(() => {
    if (!canConnect) return
    connectCounter()
    return disconnectCounter
  }, [canConnect, userId])

  return (
    // reducedMotion="user": if the phone asks for less motion, Framer drops
    // movement and keeps only fades, everywhere in the app.
    <MotionConfig reducedMotion="user">
      {phase === 'checking' ? null : canConnect ? <CounterPage /> : <LoginPage />}
    </MotionConfig>
  )
}
