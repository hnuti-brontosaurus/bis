import { fileURLToPath, URL } from "node:url"

import { defineConfig } from "vite"
import vue from "@vitejs/plugin-vue"

import { sharedConfig } from "../shared/vite.js"

const shared = sharedConfig(import.meta.url)

// https://vitejs.dev/config/
export default defineConfig({
  plugins: [vue(shared.vueOptions)],
  build: {
    chunkSizeWarningLimit: 1000,
    minify: false,
    outDir: "./dist",
    emptyOutDir: true,
  },
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
      ...shared.alias,
    },
    dedupe: shared.dedupe,
  },
  server: {
    allowedHosts: ["extras", "nginx"],
    host: "0.0.0.0",
    port: 3001,
    fs: { allow: shared.fsAllow },
  },
  base: "/extras/",
})
