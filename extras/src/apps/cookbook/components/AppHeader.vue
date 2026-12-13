<script setup>
import { NButton, NDropdown } from "naive-ui"
import { useRender } from "@/common/composables/render.js"
import { faUser } from "@fortawesome/free-regular-svg-icons"
import { faBars, faCartShopping } from "@fortawesome/free-solid-svg-icons"
import { useRoute, useRouter } from "vue-router"
import ThemeToggle from "@/common/components/ThemeToggle.vue"
import { _, translatedKey } from "@/common/composables/translations.js"
import { useAuthStore } from "@/common/data/auth.js"
import { useIngredientsStore } from "@/apps/cookbook/data/ingredients.js"
import { useUnitsStore } from "@/apps/cookbook/data/units.js"
import { useCartSummed } from "@/apps/cookbook/composables/cartSummed.js"
import { NBadge } from "naive-ui"
import { computed } from "vue"
import { storeToRefs } from "pinia"
import logo from "@/common/assets/logo.png"

const { icon } = useRender()
const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const { isChef, isAuthenticated } = storeToRefs(authStore)

const translatedMenuKey = translatedKey("menu")

const menuOptions = computed(() => [
  {
    ...translatedMenuKey("cookbook"),
    children: [
      translatedMenuKey("recipes"),
      translatedMenuKey("menus"),
      translatedMenuKey("chefs"),
      translatedMenuKey("ingredients"),
    ],
  },
  {
    ...translatedMenuKey("vegan"),
    children: [
      translatedMenuKey("manifest"),
      translatedMenuKey("how_to"),
      translatedMenuKey("risks"),
      translatedMenuKey("where_to_go"),
    ],
  },
  {
    ...translatedMenuKey("tips"),
    children: [
      translatedMenuKey("faq"),
      translatedMenuKey("bronto"),
      translatedMenuKey("dumpster_diving"),
      translatedMenuKey("zero_waste"),
    ],
  },
  {
    ...translatedMenuKey("join_us"),
  },
])

const userOptions = computed(() => {
  if (isChef.value)
    return [
      translatedMenuKey("my_recipes"),
      translatedMenuKey("settings"),
      translatedMenuKey("logout"),
    ]
  if (isAuthenticated.value)
    return [translatedMenuKey("create_profile"), translatedMenuKey("logout")]

  return [translatedMenuKey("login"), translatedMenuKey("register")]
})

// Ingredients + units back the summed-cart computation. They're cheap to
// fetch and cached in their stores; loading them in the header guarantees
// the badge has data on first paint instead of waiting for a route mount.
useIngredientsStore().fetchAll()
useUnitsStore().fetchAll()
const { unboughtCount } = useCartSummed()

const isActive = item =>
  item.key === route.name || item.children?.some(child => child.key === route.name)

const select = value => {
  if (value === "logout") {
    authStore.logout()
    router.go(0)
    return
  }
  if (["login", "register", "create_profile", "settings"].includes(value)) value = "me"
  router.push({ name: value })
}
</script>

<template>
  <header class="header">
    <router-link :to="{ name: 'home' }" class="brand display-font">
      <img :src="logo" alt="" />
      {{ _.common.cookbook }}
    </router-link>

    <nav class="navigation">
      <n-dropdown
        v-for="item in menuOptions"
        :key="item.key"
        :options="item.children"
        @select="select"
      >
        <n-button
          quaternary
          class="navigation-link"
          :class="{ active: isActive(item) }"
          @click="select(item.children ? item.children[0].key : item.key)"
          >{{ item.label }}</n-button
        >
      </n-dropdown>
    </nav>

    <div class="tools">
      <n-badge
        :value="unboughtCount"
        :show="unboughtCount > 0"
        :max="99"
        :offset="[-6, 6]"
      >
        <n-button
          :render-icon="icon(faCartShopping)"
          quaternary
          @click="router.push({ name: 'cart' })"
        />
      </n-badge>
      <n-dropdown :options="userOptions" placement="bottom-end" @select="select">
        <n-button :render-icon="icon(faUser)" quaternary />
      </n-dropdown>
      <ThemeToggle />
      <n-dropdown :options="menuOptions" placement="bottom-end" @select="select">
        <n-button class="menu-button" :render-icon="icon(faBars)" quaternary />
      </n-dropdown>
    </div>
  </header>
</template>

<style scoped>
.header {
  display: flex;
  align-items: center;
  gap: 18px;
  max-width: 1120px;
  height: 100%;
  margin: 0 auto;
  padding: 0 20px;
}

.brand {
  display: flex;
  flex: 1;
  align-items: center;
  gap: 10px;
  color: var(--text);
  font-size: 1.3rem;
  text-decoration: none;
  white-space: nowrap;
}

.brand img {
  height: 40px;
}

.navigation {
  display: none;
  align-self: stretch;
  gap: 2px;
}

.navigation-link {
  height: 100%;
  border-radius: 0;
  color: var(--muted);
}

.navigation-link.active {
  color: var(--primary-text);
  box-shadow: inset 0 -2px 0 var(--primary-text);
}

.tools {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
}

@media (min-width: 800px) {
  .navigation {
    display: flex;
  }

  .menu-button {
    display: none;
  }
}
</style>
