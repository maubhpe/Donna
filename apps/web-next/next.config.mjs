/** @type {import('next').NextConfig} */

const LOOPBACK = new Set(["127.0.0.1", "localhost", "::1"]);

function isRfc1918Ipv4(host) {
  const m = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(host);
  if (!m) return false;
  const octets = m.slice(1).map(Number);
  if (octets.some((n) => n > 255)) return false;
  const [a, b] = octets;
  if (a === 10) return true;
  if (a === 172 && b >= 16 && b <= 31) return true;
  if (a === 192 && b === 168) return true;
  return false;
}

/** Private/compose API origins only — refuse public cloud hosts. Fail closed. */
function localApiOrigin() {
  const rawEnv = process.env.DONNA_API_ORIGIN;
  const raw = (
    rawEnv === undefined || rawEnv === null ? "http://127.0.0.1:8080" : String(rawEnv)
  ).trim();
  if (!raw) {
    throw new Error("DONNA_API_ORIGIN is empty; refusing public/default cloud hosts");
  }
  let parsed;
  try {
    parsed = new URL(raw);
  } catch {
    throw new Error("DONNA_API_ORIGIN is not a valid URL");
  }
  const host = parsed.hostname.replace(/^\[|\]$/g, "").toLowerCase();
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
    throw new Error("DONNA_API_ORIGIN must be http(s)");
  }
  const singleLabel =
    !host.includes(".") && /^[a-z0-9]([a-z0-9-]*[a-z0-9])?$/.test(host);
  const allowed =
    LOOPBACK.has(host) ||
    host === "host.docker.internal" ||
    singleLabel ||
    isRfc1918Ipv4(host);
  if (!allowed) {
    throw new Error(
      "DONNA_API_ORIGIN must be loopback, Docker DNS (e.g. api), host.docker.internal, or RFC1918 — public hosts refused",
    );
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
