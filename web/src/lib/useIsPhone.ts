import { useSyncExternalStore } from 'react'

// Same breakpoint as Tailwind's `md:` (768px). Below it, we're on a phone.
const phoneQuery = '(max-width: 767px)'

function subscribe(onChange: () => void) {
  const media = window.matchMedia(phoneQuery)
  media.addEventListener('change', onChange)
  return () => media.removeEventListener('change', onChange)
}

// True on phone-width screens; re-renders when you rotate or resize.
// (Most phone styling is plain Tailwind `md:`; this is for the few things done in code.)
export function useIsPhone() {
  return useSyncExternalStore(subscribe, () => window.matchMedia(phoneQuery).matches)
}
