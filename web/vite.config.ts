import { defineConfig } from "vite";

// In development, /api is proxied to a local API (uv run uvicorn ...) on port 8000.
export default defineConfig({
  server: { proxy: { "/api": "http://127.0.0.1:8000", "/healthz": "http://127.0.0.1:8000" } },
  build: { target: "es2022", chunkSizeWarningLimit: 1200 },
});
