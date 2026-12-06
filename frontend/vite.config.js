import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// SAATHI_API=http://127.0.0.1:8010 npm run dev, when port 8000 is taken
const api = process.env.SAATHI_API ?? 'http://127.0.0.1:8000'

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      '/ws': { target: api.replace(/^http/, 'ws'), ws: true },
      '/api': api,
    },
  },
})
