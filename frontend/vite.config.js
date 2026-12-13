import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const API_TARGET = "http://127.0.0.1:8000";
const SIX_MINUTES_MS = 360000;

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/extract": {
        target: API_TARGET,
        changeOrigin: true,
        timeout: SIX_MINUTES_MS,
        proxyTimeout: SIX_MINUTES_MS,
      },
      "/health": {
        target: API_TARGET,
        changeOrigin: true,
      },
    },
  },
});

