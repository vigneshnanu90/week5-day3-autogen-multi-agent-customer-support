import { defineConfig, loadEnv } from 'vite';

// Dev server runs on :3000, the origin the backend's CORS allows by default (ALLOWED_ORIGINS).
// /api/* is proxied to the FastAPI service, so the browser never needs the backend URL in dev.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), '');
  const backend = env.BACKEND_URL || 'http://localhost:8000';
  return {
    server: {
      port: 3000,
      proxy: { '/api': { target: backend, changeOrigin: true, rewrite: (p) => p.replace(/^\/api/, '') } },
    },
    preview: { port: 3000 },
    build: { outDir: 'dist', chunkSizeWarningLimit: 1000 },
  };
});
