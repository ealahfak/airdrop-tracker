import type { NextConfig } from "next";

// Security headers (nosniff, X-Frame-Options, Referrer-Policy) TIDAK di-set di sini —
// sudah di-handle global Apache (conf-available/99-hardening.conf, Header always set),
// yang apply juga ke response redirect/error. Jangan duplikasi di dua lapisan.
const nextConfig: NextConfig = {
  outputFileTracingRoot: __dirname,
};

export default nextConfig;
