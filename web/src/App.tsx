import { useEffect } from 'react'
import { startMockServer } from './mock/mockServer'
import { CounterPage } from './pages/CounterPage'

export default function App() {
  // Mock events for now (reload the page to replay). Step 4 swaps in the live socket.
  useEffect(() => startMockServer(), [])

  return <CounterPage />
}
