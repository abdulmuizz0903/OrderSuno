// Kitchen view: open the same address with ?view=kitchen on a second screen.
// It shows every slip as it's spoken, in big type, and nothing else:
// no mic (so it never hears the counter twice), no prices, no buttons.
// Every screen already gets every event, so it needs nothing from the server.

export const isKitchen =
  typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('view') === 'kitchen'

// Past accounts: ?view=khata opens the book of earlier days (every saved order,
// day by day). Opened from the Hisaab sheet; the counter stays a link away.
export const isKhata =
  typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('view') === 'khata'

export const khataUrl = (date?: string) => `?view=khata${date ? `&date=${date}` : ''}`
export const counterUrl = () => window.location.pathname
