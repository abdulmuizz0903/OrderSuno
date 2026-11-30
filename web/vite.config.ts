import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

// Where the teammate's FastAPI server runs. Change it without editing code:
//   SERVER_URL=http://192.168.1.20:8000 npm run dev
const server = process.env.SERVER_URL ?? 'http://localhost:8000'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    // The page only ever talks to its own address. Vite forwards these paths
    // to the server, so there are no cross-origin (CORS) problems, on laptop or phone.
    proxy: {
      '/ws': { target: server.replace(/^http/, 'ws'), ws: true },
      '^/(orders|menu|tts|operator|hisaab)': server,
    },
  },
})
