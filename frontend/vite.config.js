import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'

// Dev proxy: the React app calls /api/* and Vite forwards it to Django,
// so no CORS setup is needed while developing.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://127.0.0.1:8000',
    },
  },
})
