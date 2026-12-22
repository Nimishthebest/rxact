import path from "node:path";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { defineConfig, type Plugin } from "vite";

// The built page may only load and call its own server: no trackers, no CDNs, no inline scripts.
// Build only, because Vite's dev server injects inline styles.
const CSP = "default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'none'";
const contentSecurityPolicy: Plugin = {
  name: "content-security-policy",
  apply: "build",
  transformIndexHtml: (html) => html.replace('<meta charset="utf-8">', `$&\n<meta http-equiv="Content-Security-Policy" content="${CSP}">`),
};

const API = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), tailwindcss(), contentSecurityPolicy],
  resolve: { alias: { "@": path.resolve(import.meta.dirname, "src") } },
  build: { assetsInlineLimit: 0, rolldownOptions: { input: ["index.html", "setup.html"] } },
  // `npm run dev`: this page from Vite, the API and the chat page (not rebuilt yet) from scripts/serve.py
  server: { host: "127.0.0.1", proxy: Object.fromEntries(["/datasets", "/uploads", "/ask", "/health", "/chat"].map((p) => [p, API])) },
});
