import { defineConfig } from "@playwright/test";

// Expects the whole system to be running: docker compose up
export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  use: {
    baseURL: process.env.BASE_URL ?? "http://localhost:5173",
    trace: "retain-on-failure",
    // Optional: point at an already installed Chromium instead of downloading one.
    launchOptions: { executablePath: process.env.CHROMIUM_PATH || undefined },
  },
});
