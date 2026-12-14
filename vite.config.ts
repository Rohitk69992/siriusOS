import path from 'node:path';
import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';
import tailwindcss from '@tailwindcss/vite';

const workspaceMode = process.env.SIRIUSOS_WORKSPACE_MODE ?? 'legacy';
const isolated = process.env.SIRIUSOS_E2E_BACKEND === '1';
if (!['legacy', 'server-test', 'server-review', 'server'].includes(workspaceMode) || (workspaceMode === 'server-test' && !isolated)) {
  throw new Error('Invalid workspace mode or missing isolated backend. Operational cutover is locked.');
}

export default defineConfig({
  define: { __SIRIUS_WORKSPACE_MODE__: JSON.stringify(workspaceMode) },
  // The browser client uses same-origin API routes and needs no environment variables.
  envPrefix: [],
  plugins: [react(), tailwindcss()],
  resolve: {
    alias: {
      '@': path.resolve(import.meta.dirname, 'src'),
    },
  },
  server: {
    proxy: {
      '/api': {
        target: process.env.SIRIUSOS_E2E_BACKEND === '1' ? 'http://127.0.0.1:8417' : 'http://127.0.0.1:8000',
        changeOrigin: false,
        headers: workspaceMode !== 'legacy' ? { 'X-Sirius-Workspace': workspaceMode } : {},
      },
    },
  },
  build: {
    sourcemap: false,
    target: 'es2022',
    rollupOptions: {
      output: {
        manualChunks(id) {
          if (id.includes('node_modules')) {
            if (id.includes('three')) return 'vendor-three';
            if (id.includes('motion') || id.includes('framer-motion')) return 'vendor-motion';
            if (id.includes('pdfjs-dist')) return 'vendor-pdf';
            if (id.includes('@tiptap') || id.includes('lowlight') || id.includes('highlight.js')) return 'vendor-editor';
            if (id.includes('recharts')) return 'vendor-charts';
            if (id.includes('katex')) return 'vendor-katex';
            if (id.includes('jszip')) return 'vendor-zip';
            if (id.includes('lucide-react') || id.includes('@radix-ui')) return 'vendor-ui';
          }
          return undefined;
        },
      },
    },
  },
});
