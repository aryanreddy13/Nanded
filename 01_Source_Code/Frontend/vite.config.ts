/// <reference types="vitest/config" />
import { sevaSathi } from "./seva-sathi.mjs";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react(), tailwindcss(), sevaSathi()],
  server: { port: 5173, host: "127.0.0.1" },
  test: { environment: "jsdom", globals: true, setupFiles: "./src/setupTests.ts", css: false },
});
