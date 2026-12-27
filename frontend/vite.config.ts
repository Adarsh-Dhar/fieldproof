import { defineConfig } from "vitest/config";
import { loadEnv } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig(({ mode }) => {
  // FIELDPROOF_API may come from the shell env or frontend/.env.
  const env = loadEnv(mode, process.cwd(), "");
  const apiTarget =
    process.env.FIELDPROOF_API ?? env.FIELDPROOF_API ?? "http://localhost:18000";

  return {
    plugins: [react()],
    test: {
      environment: "jsdom",
      globals: true,
      setupFiles: ["./src/test/setup.ts"],
      include: ["src/**/*.test.{ts,tsx}"],
    },
    server: {
      port: 5173,
      proxy: {
        // Forward API calls to the FastAPI backend during development.
        "/api": {
          target: apiTarget,
          changeOrigin: true,
          rewrite: (p) => p.replace(/^\/api/, ""),
        },
      },
    },
  };
});
