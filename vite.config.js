import { defineConfig } from 'vite'

const backend = process.env.RECEIPT_API_URL || 'http://127.0.0.1:8010'

export default defineConfig({
  server: {
    port: 5173,
    proxy: {
      '/upload': backend,
      '/ask': backend,
      '/evidence': backend,
      '/strip': backend,
    },
  },
})
