import type { NextConfig } from "next";

const config: NextConfig = {
  devIndicators: false,
  // Let the user finish the native folder panel before the local API proxy times out.
  experimental: { proxyTimeout: 610_000 },
  async rewrites() {
    return [
      {
        source: "/api/:path*",
        destination: "http://127.0.0.1:8100/api/:path*",
      },
    ];
  },
};
export default config;
