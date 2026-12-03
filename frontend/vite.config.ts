import { fileURLToPath, URL } from "node:url";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import { viteSingleFile } from "vite-plugin-singlefile";

// index.html has a %VITE_FONT_LINK% placeholder. Default: Heebo self-hosted from /fonts (dev and
// production). build:single overrides it with the Google Fonts link for the serverless prototype.
// Set here (not in a .env file) so a fresh clone builds without any local, git-ignored files.
process.env.VITE_FONT_LINK ??= '<link rel="stylesheet" href="/fonts/heebo.css">';

// `--mode single` produces one self-contained HTML file (used for the review prototype that is
// opened without a server). The default build is a normal multi-file Vite bundle.
export default defineConfig(({ mode }) => ({
  plugins: [react(), ...(mode === "single" ? [viteSingleFile()] : [])],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  build: {
    outDir: mode === "single" ? "dist-single" : "dist",
    target: "es2020",
  },
  server: {
    port: 5173,
    // Phase 7: the real API. Same-origin in production behind a reverse proxy.
    proxy: { "/api": { target: "http://localhost:8000", changeOrigin: false } },
  },
}));
