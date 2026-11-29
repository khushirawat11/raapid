import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

// Deployment guard: on Vercel (VERCEL=1) or when REQUIRE_API_BASE_URL=1, a production build must point at an
// explicit https backend that is not localhost. This prevents shipping a site that silently calls a dev server.
function checkApiBase(mode: string) {
  const env = { ...loadEnv(mode, process.cwd(), "VITE_"), ...process.env };
  const enforce = mode === "production" && (process.env.VERCEL === "1" || process.env.REQUIRE_API_BASE_URL === "1");
  if (!enforce) return;
  const url = (env.VITE_API_BASE_URL || "").trim();
  const problems: string[] = [];
  if (!url) problems.push("VITE_API_BASE_URL is empty");
  else {
    let u: URL | null = null;
    try { u = new URL(url); } catch { problems.push(`VITE_API_BASE_URL is not a valid URL: ${url}`); }
    if (u && u.protocol !== "https:") problems.push("VITE_API_BASE_URL must use https");
    if (u && /^(localhost|127\.|0\.0\.0\.0|\[::1\])/.test(u.hostname)) problems.push("VITE_API_BASE_URL must not point at localhost");
    if (u && u.pathname.replace(/\/+$/, "").endsWith("/api")) problems.push("VITE_API_BASE_URL must be the origin only (no /api suffix)");
  }
  if (problems.length) throw new Error("Refusing production build: " + problems.join("; "));
}

export default defineConfig(({ mode }) => {
  checkApiBase(mode);
  return {
    plugins: [react()],
    server: { port: 5173, proxy: { "/api": "http://127.0.0.1:8000" } },
  };
});
