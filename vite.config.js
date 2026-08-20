import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    watch: {
      // Database- og gjennomgangsskrivinger er appdata, ikke kildekode. Uten
      // dette vil hver kølagring kunne utløse full sideoppfriskning i dev.
      ignored: ['**/app_data/**', '**/.codex_review/**'],
    },
    proxy: {
      '/api': {
        target: 'http://127.0.0.1:8787',
        changeOrigin: false,
      },
    },
  },
})
