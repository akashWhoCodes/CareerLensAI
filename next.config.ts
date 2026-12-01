// Copyright (C) 2026 Akash Srikanth
// SPDX-License-Identifier: AGPL-3.0-only
import type { NextConfig } from "next";

const config: NextConfig = {
  devIndicators: false,
  output: "standalone",
  ...(process.env.CAREERLENS_NEXT_DIST_DIR
    ? { distDir: process.env.CAREERLENS_NEXT_DIST_DIR }
    : {}),
};

export default config;
