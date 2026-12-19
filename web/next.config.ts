import type { NextConfig } from "next";

// Static export for Vercel's free tier (F10 plan §8): no server, no image optimization, no env, no analytics.
const nextConfig: NextConfig = {
  output: "export",
  trailingSlash: true, // /weekend/ → out/weekend/index.html, so a plain static server works (scripts/serve.sh)
  images: { unoptimized: true },
  poweredByHeader: false,
  reactStrictMode: true,
};

export default nextConfig;
