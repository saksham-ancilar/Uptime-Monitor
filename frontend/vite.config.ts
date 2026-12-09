import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    port: 5173,
    // Only used by `npm run dev`; in Docker, nginx does the proxying.
    proxy: { "/api": "http://localhost:8000" },
  },
});
