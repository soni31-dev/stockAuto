import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import path from 'path'

// Override to run against another backend, e.g. the browser tests.
const API = process.env.API_TARGET ?? 'http://localhost:8000'

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  build: {
    rollupOptions: {
      output: {
        // Split the vendor libraries out of the app bundle. They change far
        // less often than app code, so browsers keep them cached across
        // deploys instead of re-downloading ~500 kB every release.
        manualChunks: {
          'react-vendor': ['react', 'react-dom', 'react-router-dom'],
          'ui-vendor': ['@base-ui/react', 'lucide-react', 'sonner', 'next-themes'],
          'util-vendor': ['axios', 'clsx', 'tailwind-merge', 'class-variance-authority'],
        },
      },
    },
  },
  server: {
    port: 3000,
    proxy: {
      '/api': {
        target: API,
        changeOrigin: true,
      },
      '/ws': {
        target: API.replace(/^http/, 'ws'),
        ws: true,
      },
    },
  },
})
