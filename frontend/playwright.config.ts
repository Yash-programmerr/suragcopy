import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests", timeout: 60_000, workers: 1,
  use: { baseURL: process.env.SURAG_UI_URL ?? "http://127.0.0.1:3001", viewport: { width: 1600, height: 1000 }, channel: process.env.PLAYWRIGHT_CHANNEL ?? "msedge", screenshot: "only-on-failure", trace: "retain-on-failure" },
  webServer: process.env.SURAG_UI_URL ? undefined : { command: "npm run dev -- --port 3001", url: "http://127.0.0.1:3001", reuseExistingServer: true, timeout: 120_000 },
});
