import { fileURLToPath, URL } from "node:url"

const SHARED = fileURLToPath(new URL(".", import.meta.url))

// Every package a file in shared/ imports. The files sit outside the app, so a
// bare import would look for node_modules next to them and find none; dedupe
// resolves these from the app instead, which must therefore install them all.
const SHARED_PACKAGES = [
  "@fortawesome/fontawesome-svg-core",
  "@fortawesome/free-solid-svg-icons",
  "@fortawesome/vue-fontawesome",
  "@tiptap/extension-image",
  "@tiptap/extension-table",
  "@tiptap/pm",
  "@tiptap/starter-kit",
  "@tiptap/vue-3",
  "emoji-picker-element",
  "emoji-picker-element-data",
  "naive-ui",
  "vue",
]

// The parts of a Vite config that let an app import shared/ as `@shared`.
export const sharedConfig = appUrl => ({
  alias: { "@shared": SHARED },
  dedupe: SHARED_PACKAGES,
  fsAllow: [fileURLToPath(new URL(".", appUrl)), SHARED],
  // the editor's emoji picker is a web component, not a Vue one
  vueOptions: {
    template: { compilerOptions: { isCustomElement: tag => tag === "emoji-picker" } },
  },
})
