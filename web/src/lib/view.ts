// Kitchen view: open the same address with ?view=kitchen on a second screen.
// It shows every slip as it's spoken, in big type, and nothing else:
// no mic (so it never hears the counter twice), no prices, no buttons.
// Every screen already gets every event, so it needs nothing from the server.

export const isKitchen =
  typeof window !== 'undefined' && new URLSearchParams(window.location.search).get('view') === 'kitchen'