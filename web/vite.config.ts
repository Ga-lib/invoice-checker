import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  build: { rollupOptions: { input: ["index.html", "app.html"] } },
  server: { proxy: { "/api": "http://localhost:8000" } },
});
