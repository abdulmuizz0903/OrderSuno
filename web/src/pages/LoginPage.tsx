import { useState, type FormEvent } from 'react'
import { logIn, makeOwner } from '../api/auth'
import { useAuthStore } from '../state/auth'

const field = 'min-h-12 w-full border-2 border-ink/50 bg-white px-3 focus:border-ink'

// Before the counter: log in, or on the very first start make the owner account.
// One slip of paper in the middle of the steel, sized for a phone first.
export function LoginPage() {
  const firstStart = useAuthStore((s) => s.phase === 'setup')
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [again, setAgain] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (firstStart && password !== again) {
      setError('Dono password ek jaise nahi hain.')
      return
    }
    setBusy(true)
    setError(null)
    try {
      if (firstStart) await makeOwner(username.trim(), password)
      else await logIn(username.trim(), password)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="flex min-h-dvh items-center justify-center px-4 py-8">
      <form
        onSubmit={(e) => void submit(e)}
        className="perforated flex w-full max-w-sm flex-col gap-4 bg-white px-5 pt-9 pb-6 shadow-[4px_6px_0_var(--color-ink)]"
      >
        <h1 className="stamped text-heading font-bold font-stretch-semi-condensed">OrderSuno</h1>
        <p className="-mt-2 text-steel-dark">
          {firstStart
            ? 'Pehli baar: dukaan ke owner ka account banayein. Owner baad mein staff ke account bana sakta hai.'
            : 'Counter kholne ke liye login karein.'}
        </p>

        <label className="flex flex-col gap-1">
          <span className="font-semibold">Username</span>
          <input
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoComplete="username"
            autoCapitalize="none"
            autoCorrect="off"
            spellCheck={false}
            required
            className={field}
          />
        </label>

        <label className="flex flex-col gap-1">
          <span className="font-semibold">Password</span>
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete={firstStart ? 'new-password' : 'current-password'}
            minLength={firstStart ? 8 : undefined}
            required
            className={field}
          />
          {firstStart && <span className="text-label text-steel-dark">Kam se kam 8 akshar.</span>}
        </label>

        {firstStart && (
          <label className="flex flex-col gap-1">
            <span className="font-semibold">Password dobara</span>
            <input
              type="password"
              value={again}
              onChange={(e) => setAgain(e.target.value)}
              autoComplete="new-password"
              required
              className={field}
            />
          </label>
        )}

        {error && (
          <p role="alert" className="font-semibold text-chili">
            {error}
          </p>
        )}

        <button
          type="submit"
          disabled={busy}
          className="min-h-14 bg-ink px-6 text-title font-bold text-slip disabled:opacity-60"
        >
          {busy ? 'Ruko…' : firstStart ? 'Account banao' : 'Login'}
        </button>
      </form>
    </main>
  )
}
