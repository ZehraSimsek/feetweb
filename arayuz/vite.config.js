import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

export default defineConfig({
  base: './',
  publicDir: false,
  plugins: [react()],
  server: {
    proxy: { '/api': process.env.ORTOLAB_BACKEND_URL || 'http://127.0.0.1:4173' },
  },
})
