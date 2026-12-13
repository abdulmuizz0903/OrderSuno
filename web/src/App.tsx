import { MotionConfig } from 'framer-motion'
import { useEffect, useState } from 'react'
import { checkAuth } from './api/auth'
import { CounterPage } from './pages/CounterPage'
import { KhataPage } from './pages/KhataPage'
import { LoginPage } from './pages/LoginPage'
import { WelcomePage } from './pages/WelcomePage'
import { useAuthStore } from './state/auth'
import { connectCounter, disconnectCounter } from './state/counterSocket'
import { langChosen } from './lib/i18n'
import { isKhata, isKitchen } from './lib/view'

export default function App() {
  const phase = useAuthStore((s) => s.phase)
  const userId = useAuthStore((s) => s.user?.id)
  const welcome = useAuthStore((s) => s.welcome)
  const [langDone, setLangDone] = useState(langChosen)

  // First: who is on this screen?
  useEffect(() => {
    void checkAuth()
  }, [])

  // Then connect, once logged in. If it can't be reached, the socket keeps retrying.
  // A new login (another user) reconnects, so the server sees the new cookie.
  // The past-accounts page only reads the records, so it needs no live socket.
  const canConnect = phase === 'in' || phase === 'open'
  useEffect(() => {
    if (!canConnect || isKhata) return
    connectCounter()
    return disconnectCounter
  }, [canConnect, userId])

  // The first time: a new phone picks its language; a new shop's owner also
  // picks a menu and the UPI ID. Not on the kitchen screen or the records page,
  // and not without a real login (the stand-in server).
  const showWelcome = phase === 'in' && !isKitchen && (welcome || !langDone)

  return (
    // reducedMotion="user": if the phone asks for less motion, Framer drops
    // movement and keeps only fades, everywhere in the app.
    <MotionConfig reducedMotion="user">
      {phase === 'checking' ? null : !canConnect ? (
        <LoginPage />
      ) : isKhata ? (
        <KhataPage />
      ) : showWelcome ? (
        <WelcomePage askLanguage={!langDone} ownerSetup={welcome} onDone={() => setLangDone(true)} />
      ) : (
        <CounterPage />
      )}
    </MotionConfig>
  )
}
