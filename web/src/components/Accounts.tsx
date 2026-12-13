import { useEffect, useState, type FormEvent } from 'react'
import { changePassword, createUser, deleteUser, listUsers, logOut, resetUserPassword } from '../api/auth'
import { useAuthStore, type Role, type User } from '../state/auth'
import { PushButton } from './PushButton'

const field = 'min-h-12 w-full border-2 border-ink/50 bg-white px-3 focus:border-ink'

type Note = { ok: boolean; text: string } | null

function Status({ note }: { note: Note }) {
  if (!note) return null
  return (
    <p role="alert" className={`font-semibold ${note.ok ? 'text-parrot' : 'text-chili'}`}>
      {note.text}
    </p>
  )
}

// Setup → Account: who is logged in, their password, logout.
// The owner also sees the shop's staff accounts: add, new password, remove.
export function Accounts() {
  const user = useAuthStore((s) => s.user)
  if (!user) {
    return <p className="text-steel-dark">Is server par account nahi hain: counter sab ke liye khula hai.</p>
  }
  return (
    <div className="flex flex-col gap-8">
      <MyAccount user={user} />
      {user.role === 'owner' && <Staff me={user} />}
    </div>
  )
}

function MyAccount({ user }: { user: User }) {
  const [current, setCurrent] = useState('')
  const [next, setNext] = useState('')
  const [note, setNote] = useState<Note>(null)
  const [busy, setBusy] = useState(false)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    try {
      await changePassword(current, next)
      setCurrent('')
      setNext('')
      setNote({ ok: true, text: 'Password badal gaya. Baaki sab devices se logout ho gaye.' })
    } catch (err) {
      setNote({ ok: false, text: (err as Error).message })
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <p>
          Login: <span className="font-bold">{user.username}</span>{' '}
          <span className="text-steel-dark">({user.role === 'owner' ? 'owner' : 'staff'})</span>
        </p>
        <PushButton onClick={() => void logOut()}>Logout</PushButton>
      </div>

      <form onSubmit={(e) => void submit(e)} className="grid gap-3 md:grid-cols-[1fr_1fr_auto] md:items-end">
        <label className="flex flex-col gap-1">
          <span className="font-semibold">Abhi ka password</span>
          <input type="password" autoComplete="current-password" required value={current}
            onChange={(e) => setCurrent(e.target.value)} className={field} />
        </label>
        <label className="flex flex-col gap-1">
          <span className="font-semibold">Naya password</span>
          <input type="password" autoComplete="new-password" minLength={8} required value={next}
            onChange={(e) => setNext(e.target.value)} className={field} />
        </label>
        <button type="submit" disabled={busy} className="min-h-12 bg-ink px-5 font-bold text-slip disabled:opacity-60">
          Badlo
        </button>
      </form>
      <Status note={note} />
    </section>
  )
}

function Staff({ me }: { me: User }) {
  const [users, setUsers] = useState<User[] | null>(null)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [role, setRole] = useState<Role>('staff')
  const [note, setNote] = useState<Note>(null)

  const load = () =>
    listUsers().then(setUsers, (err: Error) => setNote({ ok: false, text: err.message }))
  useEffect(() => {
    void load()
  }, [])

  async function add(e: FormEvent) {
    e.preventDefault()
    try {
      const made = await createUser(username.trim(), password, role)
      setUsername('')
      setPassword('')
      setNote({ ok: true, text: `${made.username} ka account ban gaya.` })
      await load()
    } catch (err) {
      setNote({ ok: false, text: (err as Error).message })
    }
  }

  async function remove(u: User) {
    if (!window.confirm(`${u.username} ka account hatayein?`)) return
    try {
      await deleteUser(u.id)
      setNote({ ok: true, text: `${u.username} hata diya.` })
      await load()
    } catch (err) {
      setNote({ ok: false, text: (err as Error).message })
    }
  }

  async function reset(u: User) {
    const pass = window.prompt(`${u.username} ka naya password (kam se kam 8 akshar):`)
    if (!pass) return
    try {
      await resetUserPassword(u.id, pass)
      setNote({ ok: true, text: `${u.username} ka password badal gaya.` })
    } catch (err) {
      setNote({ ok: false, text: (err as Error).message })
    }
  }

  return (
    <section className="flex flex-col gap-4">
      <h3 className="text-title font-bold">Staff</h3>
      <p className="-mt-2 text-label text-steel-dark">
        Staff counter chala sakte hain: slips, bill, hisaab. Menu, UPI, awaaz aur accounts sirf owner badalta hai.
      </p>

      <ul className="flex flex-col">
        {users?.map((u) => (
          <li key={u.id} className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b-2 border-dashed border-ink/30 py-2">
            <span className="min-w-0 flex-1 break-all font-semibold">
              {u.username} <span className="font-normal text-steel-dark">· {u.role}</span>
            </span>
            {u.id !== me.id && (
              <span className="flex gap-1">
                <button type="button" onClick={() => void reset(u)} className="min-h-12 px-3 font-semibold">
                  Password
                </button>
                <button type="button" onClick={() => void remove(u)} className="min-h-12 px-3 font-semibold text-chili">
                  Hatao
                </button>
              </span>
            )}
          </li>
        ))}
      </ul>

      <form onSubmit={(e) => void add(e)} className="grid grid-cols-2 gap-3 md:grid-cols-[1fr_1fr_8rem_auto] md:items-end">
        <label className="col-span-2 flex flex-col gap-1 md:col-span-1">
          <span className="font-semibold">Username</span>
          <input required value={username} onChange={(e) => setUsername(e.target.value)} autoCapitalize="none"
            autoCorrect="off" spellCheck={false} autoComplete="off" className={field} />
        </label>
        <label className="col-span-2 flex flex-col gap-1 md:col-span-1">
          <span className="font-semibold">Password</span>
          <input type="password" required minLength={8} value={password} autoComplete="new-password"
            onChange={(e) => setPassword(e.target.value)} className={field} />
        </label>
        <label className="flex flex-col gap-1">
          <span className="font-semibold">Role</span>
          <select value={role} onChange={(e) => setRole(e.target.value as Role)} className={field}>
            <option value="staff">Staff</option>
            <option value="owner">Owner</option>
          </select>
        </label>
        <button type="submit" className="min-h-12 self-end bg-ink px-5 font-bold text-slip">
          + Jodo
        </button>
      </form>
      <Status note={note} />
    </section>
  )
}
