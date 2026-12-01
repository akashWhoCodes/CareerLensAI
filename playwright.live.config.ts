// Copyright (C) 2026 Akash Srikanth
// SPDX-License-Identifier: AGPL-3.0-only
import { defineConfig } from "@playwright/test";

const url = process.env.CAREERLENS_LIVE_BASE_URL ?? "http://127.0.0.1:3101";
const port = new URL(url).port || "3101";

export default defineConfig({
  testDir: "./tests-live",
  workers: 1,
  timeout: 180_000,
  reporter: "line",
  use: {
    actionTimeout: 15_000,
    baseURL: url,
    channel: "chromium",
    trace: "off",
    screenshot: "off",
    video: "off",
  },
  webServer: {
    command: `node node_modules/next/dist/bin/next dev --hostname 127.0.0.1 --port ${port}`,
    url,
    reuseExistingServer: process.env.CAREERLENS_LIVE_SERVER_READY === "1",
    timeout: 60_000,
  },
});
