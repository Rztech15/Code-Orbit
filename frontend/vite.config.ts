import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// In development the API runs on port 8000. The proxy makes the browser see one site, so login cookies
// and the server's Origin check behave exactly as they do in production behind a rewrite.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/api": { target: "http://localhost:8000", changeOrigin: false } },
  },
});
