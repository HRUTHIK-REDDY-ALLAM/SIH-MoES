// Production: plain files in out/, served by the API server or any static host.
// Development: `npm run dev` shows the site on :3000 and passes /api and /data on to the server on :8000.
const api = process.env.VARSHA_API || "http://localhost:8000";
const basePath = process.env.NEXT_PUBLIC_BASE_PATH || "";

/** @type {import('next').NextConfig} */
const production = { output: "export", trailingSlash: true, images: { unoptimized: true }, ...(basePath ? { basePath } : {}) };

/** @type {import('next').NextConfig} */
const development = {
  skipTrailingSlashRedirect: true,
  rewrites: async () => [
    { source: "/api/:path*", destination: `${api}/api/:path*` },
    { source: "/data/:path*", destination: `${api}/data/:path*` },
  ],
};

const config = process.env.NODE_ENV === "development" ? development : production;
export default config;
