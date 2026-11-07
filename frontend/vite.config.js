import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// `npm run dev` serves the UI on port 5173 and forwards API calls to the Python server on port 8000.
// `npm run build` writes the static site to dist/, which api.py serves directly.
export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/api": "http://localhost:8000" } },
});
