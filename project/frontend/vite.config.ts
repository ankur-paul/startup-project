import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'node:path'

const apiTarget = process.env.VITE_API_TARGET ?? 'http://localhost:8000'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: { '@': path.resolve(__dirname, 'src') },
  },
  server: {
    port: 5173,
    // Without VITE_USE_MOCKS=true the app talks to FastAPI: /api/... goes there with /api
    // stripped. File URLs from the API (exported .docx, uploaded images) are /files/...
    // at the root, so /files goes there unchanged.
    proxy: {
      '/api': {
        target: apiTarget,
        changeOrigin: true,
        rewrite: (p) => p.replace(/^\/api/, ''),
      },
      '/files': { target: apiTarget, changeOrigin: true },
    },
  },
})
