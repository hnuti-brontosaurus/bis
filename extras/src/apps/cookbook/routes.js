import { useAuthStore } from "@/common/data/auth.js"

// Article slugs (backend `Article.Slug`, also the menu keys) and their paths.
const articlePaths = {
  manifest: "manifest",
  how_to: "jak-zacit",
  risks: "zdravotni-rizika",
  where_to_go: "kam-dal",
  faq: "caste-dotazy",
  bronto: "vareni-na-akci",
  dumpster_diving: "dumpster-diving",
  zero_waste: "zero-waste",
  join_us: "pridej-se",
}

export const cookbookRoutes = [
  {
    path: "/kucharka/",
    component: () => import("@/apps/cookbook/CookbookLayout.vue"),
    children: [
      {
        path: "",
        name: "home",
        component: () => import("@/apps/cookbook/views/HomeView.vue"),
      },
      {
        path: "ucet/",
        name: "me",
        meta: { back: { name: "home" } },
        component: () => import("@/apps/cookbook/views/MeView.vue"),
      },
      {
        path: "recepty/",
        name: "recipes",
        meta: { back: { name: "home" } },
        component: () => import("@/apps/cookbook/views/RecipesView.vue"),
      },
      {
        path: "recept/:id/",
        name: "recipe",
        meta: { back: { name: "recipes" } },
        component: () => import("@/apps/cookbook/views/RecipeView.vue"),
      },
      {
        path: "recept/:id/upravit/",
        name: "edit_recipe",
        meta: {
          requiresAuth: true,
          back: route => ({ name: "recipe", params: { id: route.params.id } }),
        },
        component: () => import("@/apps/cookbook/views/EditRecipeView.vue"),
      },
      {
        path: "recept/vytvorit/",
        name: "create_recipe",
        meta: { requiresAuth: true, back: { name: "recipes" } },
        component: () => import("@/apps/cookbook/views/EditRecipeView.vue"),
      },
      {
        path: "jidelnicky/",
        name: "menus",
        meta: { back: { name: "home" } },
        component: () => import("@/apps/cookbook/views/TodoView.vue"),
      },
      {
        path: "kucharstvo/",
        name: "chefs",
        meta: { back: { name: "home" } },
        component: () => import("@/apps/cookbook/views/ChefsView.vue"),
      },
      {
        path: "prisady/",
        name: "ingredients",
        meta: { back: { name: "home" } },
        component: () => import("@/apps/cookbook/views/IngredientsView.vue"),
      },
      {
        path: "kosik/",
        name: "cart",
        meta: { back: { name: "recipes" } },
        component: () => import("@/apps/cookbook/views/CartView.vue"),
      },
      {
        path: "prisada/:id/upravit/",
        name: "edit_ingredient",
        meta: { requiresAuth: true, back: { name: "ingredients" } },
        component: () => import("@/apps/cookbook/views/EditIngredientView.vue"),
      },
      {
        path: "prisada/vytvorit/",
        name: "create_ingredient",
        meta: { requiresAuth: true, back: { name: "ingredients" } },
        component: () => import("@/apps/cookbook/views/EditIngredientView.vue"),
      },
      ...Object.entries(articlePaths).map(([slug, path]) => ({
        path: `${path}/`,
        name: slug,
        props: { slug },
        meta: { back: { name: "home" } },
        component: () => import("@/apps/cookbook/views/ArticleView.vue"),
      })),
    ],
  },
]

// Writing recipes and ingredients needs a chef profile, made on the account page.
export const requireChef = to => {
  if (to.meta.requiresAuth && !useAuthStore().isChef) {
    return { name: "me", query: { next: to.fullPath } }
  }
}
