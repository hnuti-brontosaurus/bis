import { createRouter, createWebHistory } from "vue-router"
import { cookbookRoutes, requireChef } from "@/apps/cookbook/routes.js"
import { gamebookRoutes, requireLogin } from "@/apps/gamebook/routes.js"

const router = createRouter({
  history: createWebHistory("/"),
  scrollBehavior(to, from, savedPosition) {
    return savedPosition || { top: 0 }
  },
  routes: [...cookbookRoutes, ...gamebookRoutes],
})

router.beforeEach(requireChef)
router.beforeEach(requireLogin)

// A tab opened before a deploy still asks for the previous build's chunks,
// which the new deploy no longer has, so load the target page afresh instead.
const missingChunkErrors = new WeakSet()
window.addEventListener("vite:preloadError", event =>
  missingChunkErrors.add(event.payload),
)

router.onError((error, to) => {
  if (missingChunkErrors.has(error))
    window.location.assign(router.resolve(to.fullPath).href)
})

export default router
