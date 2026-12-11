import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

const proxy = Object.fromEntries(
  ['/api', '/docs', '/openapi.json'].map((path) => [
    path,
    { target: 'http://127.0.0.1:8000', changeOrigin: true }
  ])
);

// Split third-party code into stable, separately cacheable chunks so an
// application change does not force browsers to re-download React or the
// chart library. Leaflet stays inside the lazily loaded map workspace.
const vendorChunks = [
  ['vendor-react', ['/node_modules/react/', '/node_modules/react-dom/', '/node_modules/scheduler/']],
  ['vendor-charts', ['/node_modules/recharts/', '/node_modules/d3-', '/node_modules/victory-vendor/']]
];

export default defineConfig({
  plugins: [react()],
  server: { proxy },
  build: {
    rollupOptions: {
      output: {
        manualChunks(id) {
          const match = vendorChunks.find(([, paths]) =>
            paths.some((path) => id.includes(path))
          );
          return match ? match[0] : undefined;
        }
      }
    }
  }
});
