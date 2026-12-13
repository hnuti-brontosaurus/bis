import { fileURLToPath, URL } from "node:url"
import { defineConfig } from "vitest/config"

import { sharedConfig } from "../shared/vite.js"

const shared = sharedConfig(import.meta.url)

export default defineConfig({
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
      ...shared.alias,
    },
    dedupe: shared.dedupe,
  },
  test: {
    environment: "jsdom",
    include: ["src/**/__tests__/**/*.{test,spec}.{js,mjs,ts}"],
    globals: false,
  },
})
