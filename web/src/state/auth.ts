import { create } from 'zustand'

// Who is using this screen. The server keeps the login in an HttpOnly cookie,
// so the page never sees the token; it only asks GET /api/auth/status.
//
//   checking: asking the server
//   setup:    the shop has no accounts yet: make the owner
//   login:    show the login screen
//   in:       logged in as `user`
//   open:     the server has no accounts at all (the frontend's fake server, or
//             an older backend), or it can't be reached yet: show the counter;
//             the socket says if it's offline, and a later 401 asks for a login.

export type Role = 'owner' | 'staff'

export interface User {
  id: number
  username: string
  role: Role
  created_at: string
  last_login_at: string | null
}

export type AuthPhase = 'checking' | 'setup' | 'login' | 'in' | 'open'

interface AuthState {
  phase: AuthPhase
  user: User | null
  // The owner of a brand-new shop: show the welcome flow (menu, UPI) once.
  welcome: boolean
  // The online preview: show the "limited preview" note, with where to get the full app.
  preview: { repo_url: string } | null
  setStatus: (status: { needs_setup: boolean; user: User | null; welcome?: boolean; preview?: { repo_url: string } | null }) => void
  welcomeDone: () => void
  setOpen: () => void
  loggedIn: (user: User) => void
  loggedOut: () => void
}

export const useAuthStore = create<AuthState>()((set) => ({
  phase: 'checking',
  user: null,
  welcome: false,
  preview: null,
  setStatus: ({ needs_setup, user, welcome = false, preview = null }) =>
    set({ user, preview, welcome: !!user && welcome, phase: user ? 'in' : needs_setup ? 'setup' : 'login' }),
  welcomeDone: () => set({ welcome: false }),
  setOpen: () => set({ phase: 'open', user: null }),
  loggedIn: (user) => set({ user, phase: 'in' }),
  loggedOut: () => set({ user: null, phase: 'login', welcome: false }),
}))

// The owner sets the shop up; staff run the counter. With no accounts (open), all is allowed.
export const useIsOwner = () => useAuthStore((s) => s.phase === 'open' || s.user?.role === 'owner')
