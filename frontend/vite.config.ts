import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The backend (../backend) listens on 8080; in development its API is proxied
// so the browser talks to one origin.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: { "/v1": process.env.MODELGEN_API ?? "http://localhost:8080" },
  },
});
