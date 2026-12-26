import { readFileSync } from "node:fs";
import react from "@vitejs/plugin-react";
/// <reference types="vitest" />
import { defineConfig } from "vite";

// https://vitejs.dev/config/
const version = /^version = "(.+)"/m.exec(
  readFileSync(new URL("../pyproject.toml", import.meta.url), "utf8"),
)?.[1];

export default defineConfig(<any>{
  define: { __APP_VERSION__: JSON.stringify(version) },
  plugins: [react()],
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: "./src/test/setup.ts",
    exclude: ["e2e/**", "node_modules/**"],
  },
  server: {
    allowedHosts: ['goliath'],
    port: 10719,
    strictPort: true,
    proxy: {
      "/api": {
        target: "http://localhost:10718",
        changeOrigin: true,
        secure: false,
      },
      "/mcp": {
        target: "http://localhost:10718",
        changeOrigin: true,
        secure: false,
      },
    },
  },
});
