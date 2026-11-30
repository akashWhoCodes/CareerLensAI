import type { NextConfig } from "next";

const config: NextConfig = {
  devIndicators: false,
  output: "standalone",
  ...(process.env.CAREERLENS_NEXT_DIST_DIR
    ? { distDir: process.env.CAREERLENS_NEXT_DIST_DIR }
    : {}),
};

export default config;
