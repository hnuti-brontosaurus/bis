import { useAuthStore } from "@/common/data/auth.js"

export const gamebookRoutes = [
  {
    path: "/sbornik/",
    component: () => import("@/apps/gamebook/GamebookLayout.vue"),
    children: [
      {
        path: "",
        name: "gamebook",
        component: () => import("@/apps/gamebook/views/GamesView.vue"),
      },
      {
        path: "prihlaseni/",
        name: "gamebook-login",
        meta: { back: { name: "gamebook" } },
        component: () => import("@/apps/gamebook/views/LoginView.vue"),
      },
      {
        path: "program/vytvorit/",
        name: "gamebook-create",
        meta: { requiresLogin: true, back: { name: "gamebook" } },
        component: () => import("@/apps/gamebook/views/EditGameView.vue"),
      },
      {
        path: "program/:id/",
        name: "gamebook-game",
        props: route => ({ id: Number(route.params.id) }),
        meta: { back: { name: "gamebook" } },
        component: () => import("@/apps/gamebook/views/GameView.vue"),
      },
      {
        path: "program/:id/upravit/",
        name: "gamebook-edit",
        props: route => ({ id: Number(route.params.id) }),
        meta: {
          requiresLogin: true,
          back: route => ({ name: "gamebook-game", params: route.params }),
        },
        component: () => import("@/apps/gamebook/views/EditGameView.vue"),
      },
    ],
  },
]

export const requireLogin = to => {
  if (to.meta.requiresLogin && !useAuthStore().isAuthenticated) {
    return { name: "gamebook-login", query: { next: to.fullPath } }
  }
}
