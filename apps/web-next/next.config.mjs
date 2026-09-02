/** @type {import('next').NextConfig} */

const LOOPBACK = new Set(["127.0.0.1", "localhost", "::1"]);

function localApiOrigin() {
  const raw = (process.env.DONNA_API_ORIGIN || "http://127.0.0.1:8080").trim();
  let parsed;
  try {
    parsed = new URL(raw);
  } catch {
    throw new Error("DONNA_API_ORIGIN is not a valid URL");
  }
  const host = parsed.hostname.replace(/^\[|\]$/g, "").toLowerCase();
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new Error("DONNA_API_ORIGIN must be http(s) on loopback");
  }
  if (!LOOPBACK.has(host)) {
    throw new Error("DONNA_API_ORIGIN must be loopback (127.0.0.1, localhost, ::1)");
  }
  return parsed.origin;
}

const apiOrigin = localApiOrigin();

const nextConfig = {
  reactStrictMode: true,
  images: {
    unoptimized: true,
  },
  async rewrites() {
    return [
      {
        source: "/v1/:path*",
        destination: `${apiOrigin}/v1/:path*`,
      },
    ];
  },
};

export default nextConfig;