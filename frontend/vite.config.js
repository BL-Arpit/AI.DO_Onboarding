// Configure production bundling and the development API proxy.
import { defineConfig } from "vite";
export default defineConfig({
  base: "/",
  build: { outDir: "dist", emptyOutDir: true },
  server: {
    proxy: {
      "/api": "http://127.0.0.1:3000",
      "/assets/favicon.svg": "http://127.0.0.1:3000",
    },
  },
});
