import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';
import type { Plugin } from 'vite';
import { defineConfig } from 'vitest/config';

/**
 * When the dev server is opened to the network (--host), label every request it forwards to the
 * backend. The backend then never signs those in automatically (DEV_AUTO_LOGIN): behind this proxy,
 * every visitor looks like this computer, and the Host header can be faked.
 */
function markExposedProxy(): Plugin {
  const loopback = new Set(['localhost', '127.0.0.1', '::1']);
  return {
    name: 'floodfront-mark-exposed-proxy',
    configResolved(config) {
      const host = config.server.host;
      const exposed = host === true || (typeof host === 'string' && !loopback.has(host));
      if (!exposed) return;
      for (const entry of Object.values(config.server.proxy ?? {})) {
        if (typeof entry === 'object') entry.headers = { ...entry.headers, 'X-FloodFront-Exposed': '1' };
      }
    },
  };
}

// Dev: the UI on 5173 (3000 is often taken on the demo laptop), the API and WebSocket proxied
// to the backend on 8000. The Host header is kept, so the backend's same-origin WebSocket check passes.
export default defineConfig({
  plugins: [react(), tailwindcss(), markExposedProxy()],
  // MapLibre's worker is an ES module (it imports its shared chunk)
  worker: { format: 'es' },
  server: {
    port: 5173,
    strictPort: true,
    proxy: {
      '/api': { target: 'http://127.0.0.1:8000' },
      '/ws': { target: 'ws://127.0.0.1:8000', ws: true },
    },
  },
  build: { outDir: 'dist', sourcemap: false, chunkSizeWarningLimit: 1500 },
  test: { environment: 'jsdom', include: ['src/**/*.test.{ts,tsx}'], setupFiles: ['src/test/setup.ts'] },
});
