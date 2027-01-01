import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'path'
import { defineConfig } from 'vite'

const API = process.env.COLIGO_API_URL ?? 'http://localhost:8000'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { '@': path.resolve(import.meta.dirname, './src') }
  },
  server: {
    proxy: Object.fromEntries(['/api', '/chat', '/cutoffs', '/files'].map((p) => [p, API]))
  }
})
