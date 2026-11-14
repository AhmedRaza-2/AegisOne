/** @type {import('next').NextConfig} */
// Security headers on every page (defence in depth; the Caddy proxy adds HSTS and the same set in production).
const SECURITY_HEADERS = [
  { key: 'X-Content-Type-Options', value: 'nosniff' },
  { key: 'X-Frame-Options', value: 'DENY' },                      // the dashboard is never framed (clickjacking)
  { key: 'Referrer-Policy', value: 'strict-origin-when-cross-origin' },
  { key: 'Permissions-Policy', value: 'camera=(), microphone=(), geolocation=(), payment=(), usb=()' },
  { key: 'Cross-Origin-Opener-Policy', value: 'same-origin' },
];

const nextConfig = {
  async headers() {
    return [
      { source: '/:path*', headers: SECURITY_HEADERS },
      { source: '/dashboard/admin/setup', headers: [{ key: 'Referrer-Policy', value: 'no-referrer' }] },
    ];
  },
  poweredByHeader: false,
  // The dashboard does not use next/image; turning the optimizer off removes the /_next/image attack surface
  // (several 2026 Next.js advisories, including remote code execution, were in the Image Optimization API).
  images: { unoptimized: true },
  reactStrictMode: false,
  eslint: {
    ignoreDuringBuilds: true,
  },
  typescript: {
    // type errors are caught by `npm run typecheck` in CI (.github/workflows/ci.yml)
    ignoreBuildErrors: true,
  },
};

module.exports = nextConfig;
