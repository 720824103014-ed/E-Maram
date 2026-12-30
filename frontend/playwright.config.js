import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  timeout: 30000,
  use: {
    baseURL: process.env.PLAYWRIGHT_BASE_URL || "http://localhost:5173",
    viewport: { width: 360, height: 780 },
    channel: process.env.PLAYWRIGHT_CHANNEL || "msedge"
  }
});
