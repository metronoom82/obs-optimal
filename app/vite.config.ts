import path from "path"
import react from "@vitejs/plugin-react"
import { defineConfig } from "vite"
import { inspectAttr } from "kimi-plugin-inspect-react"

// https://vite.dev/config/
// Gebruik basis '/' zodat /assets/... ook na F5 op /scan, /optimize enz. correct laadt.
// /api verzoeken gaan relatief ('/api/...') zodat het via 127.0.0.1:8090 direct én via
// de Vite dev-proxy in ontwikkeling werkt (geen 'localhost' cross-origin nodig).
export default defineConfig({
  base: "/",
  plugins: [inspectAttr(), react()],
  server: {
    host: true,
    port: 3000,
    allowedHosts: true,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8090",
        changeOrigin: true,
      },
    },
  },
  preview: {
    host: true,
    allowedHosts: true,
  },
  resolve: {
    alias: {
      "@": path.resolve(__dirname, "./src"),
    },
  },
});
