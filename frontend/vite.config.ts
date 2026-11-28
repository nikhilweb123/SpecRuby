/// <reference types="vitest/config" />
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    // Same-origin API calls in dev, mirroring the Nginx setup in Docker
    // 127.0.0.1, not localhost: uvicorn binds IPv4 and Windows resolves localhost to ::1 first (slow fallback)
    proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: false } },
  },
  test: {
    environment: "jsdom",
    // Worker threads start reliably on low-memory Windows machines; the default forks pool timed out there.
    pool: "threads",
    maxWorkers: 2,
    testTimeout: 15_000,
    exclude: ["e2e/**", "node_modules/**"],
    setupFiles: ["./src/test/setup.ts"],
    css: false,
  },
});
