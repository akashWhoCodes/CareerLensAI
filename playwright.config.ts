import { defineConfig } from "@playwright/test";

const url = "http://127.0.0.1:3100";

export default defineConfig({
  testDir: "./tests",
  workers: 2,
  use: { actionTimeout: 8_000, baseURL: url, channel: "chromium", trace: "retain-on-failure" },
  webServer: {
    command: "node node_modules/next/dist/bin/next dev --hostname 127.0.0.1 --port 3100",
    url,
    reuseExistingServer: !process.env.CI,
  },
});
