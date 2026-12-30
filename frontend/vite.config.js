import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { VitePWA } from "vite-plugin-pwa";

const apiTarget = process.env.VITE_API_PROXY_TARGET || "http://localhost:8000";

export default defineConfig({
  plugins: [
    react(),
    VitePWA({
      registerType: "autoUpdate",
      manifest: {
        name: "E-Maram: From Stump to Sapling",
        short_name: "E-Maram",
        description: "Tree-cutting permission and monitoring platform for Kanniyakumari",
        theme_color: "#1b5e20",
        background_color: "#ffffff",
        display: "standalone",
        start_url: "/"
      }
    })
  ],
  server: {
    host: "0.0.0.0",
    port: 5173,
    watch: {
      usePolling: true
    },
    proxy: {
      "/api": {
        target: apiTarget,
        changeOrigin: true
      }
    }
  }
});
