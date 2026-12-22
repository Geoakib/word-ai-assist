import path from "node:path";
import { fileURLToPath } from "node:url";

import react from "@vitejs/plugin-react";
import devCerts from "office-addin-dev-certs";
import { defineConfig } from "vite";

const rootDir = path.dirname(fileURLToPath(import.meta.url));

export default defineConfig(async ({ command }) => {
  const https = command === "serve" ? await devCerts.getHttpsServerOptions() : undefined;

  return {
    base: "./",
    plugins: [react()],
    server: {
      host: "localhost",
      port: 3000,
      strictPort: true,
      https,
    },
    build: {
      outDir: "dist",
      emptyOutDir: true,
      sourcemap: false,
      target: "es2022",
      rollupOptions: {
        input: {
          taskpane: path.resolve(rootDir, "taskpane.html"),
        },
      },
    },
  };
});
