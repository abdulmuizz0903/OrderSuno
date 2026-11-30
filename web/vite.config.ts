import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import basicSsl from '@vitejs/plugin-basic-ssl'

// Where the teammate's FastAPI server runs. Change it without editing code:
//   SERVER_URL=http://192.168.1.20:8000 npm run dev
const server = process.env.SERVER_URL ?? 'http://localhost:8000'

// `npm run dev:phone`: open the app to the Wi-Fi over HTTPS, because phones
// only allow the mic on https:// pages (localhost is the one exception).
const phone = Boolean(process.env.PHONE)

// In dev, the backend runs separately (uvicorn on :8000). The proxy makes it
// look same-origin, exactly like nginx does in Docker.
const backend = process.env.BACKEND_URL ?? 'http://localhost:8000'

export default defineConfig({
  plugins: [react(), tailwindcss(), phone && basicSsl()],
  server: {
    host: phone, // true = reachable at https://<laptop-ip>:5173
    // The page only ever talks to its own address. Vite forwards these paths
    // to the server, so there are no cross-origin (CORS) problems, on laptop or phone.
    proxy: {
      '/ws': { target: server.replace(/^http/, 'ws'), ws: true },
      '^/(orders|menu|tts|operator|hisaab)': server,
  plugins: [react(), tailwindcss()],
  server: {
    proxy: {
      '/api': backend,
      '/ws': { target: backend.replace(/^http/, 'ws'), ws: true },
    },
  },
})
