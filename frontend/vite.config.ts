import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The build goes straight into the backend package, so FastAPI serves UI and API on one port.
export default defineConfig({
  plugins: [react()],
  build: { assetsInlineLimit: 0, outDir: "../backend/semantic_forge/static", emptyOutDir: true, sourcemap: false, chunkSizeWarningLimit: 1500 },
  server: { port: 5173, proxy: { "/api": "http://127.0.0.1:8100" } },
});
