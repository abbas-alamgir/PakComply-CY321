/// <reference types="vitest" />
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import { fileURLToPath } from 'url';
import path from 'path';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

export default defineConfig({
  plugins: [react()],
  server: {
    // The real API (/api/v1) goes to Django. Same origin for the browser, so the
    // session and CSRF cookies just work. Host is kept (no changeOrigin) so
    // Django's CSRF origin check sees http://localhost:5173.
    proxy: {
      '/api/v1': { target: 'http://127.0.0.1:8000' },
    },
  },
  resolve: {
    alias: {
      '@': path.resolve(__dirname, './src'),
    },
  },
  test: {
    globals: true,
    environment: 'jsdom',
    setupFiles: ['./src/test/setup.ts'],
  },
});
