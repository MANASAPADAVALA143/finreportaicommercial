import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import path from 'path';

export default defineConfig(({ mode }) => ({
  plugins: [react({ jsxRuntime: 'automatic' })],
  optimizeDeps: {
    include: ['react', 'react-dom', 'react-dom/client', 'react/jsx-runtime'],
  },
  // Prefer TypeScript sources over stale co-located .js (avoids wrong component loading).
  resolve: {
    alias: { '@': path.resolve(__dirname, './src') },
    dedupe: ['react', 'react-dom'],
    extensions: ['.mjs', '.mts', '.tsx', '.ts', '.jsx', '.js', '.json'],
  },
  // Default `/` so local `vite preview`, static servers, and root hosting load JS/CSS correctly.
  // GitHub Pages: `npm run build:deploy` uses --mode github-pages for the subpath below.
  base:
    process.env.VERCEL === '1'
      ? '/'
      : mode === 'github-pages'
        ? '/finreportaicommercial/'
        : '/',
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes('/src/pages/gulftax/') || id.includes('/src/pages/audit/')) {
            return 'gulftax-suite';
          }
          return undefined;
        },
      },
    },
  },
  // Static Office Add-in is served from `public/addin/` → http://localhost:3006/addin/taskpane.html
  server: {
    port: 3006,
    /** Always 3006 — never auto-increment (avoids broken bookmarks during demos). */
    strictPort: true,
    /** Opens the correct URL; this project uses 3006 (not Vite’s default 5173). */
    open: true,
    proxy: {
      // Local M02.1 E2E: browser calls same-origin /api → proxy to Render.
      // Render CORS allows localhost:3000/5173 but NOT 127.0.0.1:3006.
      '/api': {
        target: process.env.VITE_DEV_PROXY_TARGET || 'https://finreportaicommercial.onrender.com',
        changeOrigin: true,
        secure: true,
      },
    },
  }
}));
