/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  async redirects() {
    // Phase 1 exposed the health check at /dashboard. It now lives in
    // Settings → Connection, and the header shows live backend status.
    return [{ source: "/dashboard", destination: "/settings", permanent: false }];
  },
  async rewrites() {
    return [{ source: "/local-api/:path*", destination: `${process.env.SURAG_API_UPSTREAM ?? "http://127.0.0.1:8001"}/:path*` }];
  },
};

export default nextConfig;
