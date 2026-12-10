import type { NextConfig } from "next";
import createNextIntlPlugin from 'next-intl/plugin';

const withNextIntl = createNextIntlPlugin();

// FastAPI backend as seen from the Next.js server. Rewrites are fixed at build time,
// so set API_URL_INTERNAL before `npm run build` (e.g. http://api:8000 in Docker Compose).
const API_URL = process.env.API_URL_INTERNAL || 'http://localhost:8000';

const nextConfig: NextConfig = {
  /* config options here */
  reactCompiler: true,
  // @ts-ignore
  allowedDevOrigins: ["https://vocarank.live", "http://vocarank.live", "vocarank.live"],
  images: {
    remotePatterns: [
      {
        protocol: 'https',
        hostname: 'lh3.googleusercontent.com',
        pathname: '/**',
      },
    ],
  },
  async rewrites() {
    return [
      {
        source: '/api/auth/me',
        destination: `${API_URL}/auth/me`,
      },
      {
        source: '/api/auth/avatar',
        destination: `${API_URL}/auth/avatar`,
      },
      {
        source: '/api/:path((?!auth/).*)',
        destination: `${API_URL}/:path*`,
      },
    ];
  },
};

export default withNextIntl(nextConfig);
