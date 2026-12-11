import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
// Fonts ship with the app, not from Google: they load on patchy 4G and offline.
// "standard" files carry both axes, weight and width (the condensed totals need width).
// Each script is its own file; the browser only fetches Devanagari or Bangla
// when a slip actually shows those letters.
import '@fontsource-variable/anek-latin/standard.css'
import '@fontsource-variable/anek-devanagari/standard.css'
import '@fontsource-variable/anek-bangla/standard.css'
import '@fontsource/kalam/400.css'
import '@fontsource/kalam/700.css'
import './index.css'
import App from './App.tsx'

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
)