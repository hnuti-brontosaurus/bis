<script setup>
import { NButton, NDropdown } from "naive-ui"
import { faUser } from "@fortawesome/free-regular-svg-icons"
import { faDice, faPlus } from "@fortawesome/free-solid-svg-icons"
import { FontAwesomeIcon } from "@fortawesome/vue-fontawesome"
import { storeToRefs } from "pinia"
import { computed } from "vue"
import { useRoute, useRouter } from "vue-router"
import ThemeToggle from "@/common/components/ThemeToggle.vue"
import { icon } from "@/common/composables/render.js"
import { _ } from "@/common/composables/translations.js"
import { useAuthStore } from "@/common/data/auth.js"

const route = useRoute()
const router = useRouter()
const authStore = useAuthStore()
const { isAuthenticated } = storeToRefs(authStore)

const userOptions = computed(() => [
  { key: "logout", label: _.value.gamebook.sign_out },
])

const signIn = () =>
  router.push({ name: "gamebook-login", query: { next: route.fullPath } })

const selectUserOption = () => {
  authStore.logout()
  router.go(0)
}
</script>

<template>
  <header class="header">
    <router-link :to="{ name: 'gamebook' }" class="brand display-font">
      <font-awesome-icon :icon="faDice" class="brand-icon" />
      {{ _.gamebook.title }}
    </router-link>

    <div class="tools">
      <n-button
        quaternary
        :render-icon="icon(faPlus)"
        @click="router.push({ name: 'gamebook-create' })"
        >{{ _.gamebook.create }}</n-button
      >
      <n-dropdown
        v-if="isAuthenticated"
        :options="userOptions"
        placement="bottom-end"
        @select="selectUserOption"
      >
        <n-button :render-icon="icon(faUser)" quaternary />
      </n-dropdown>
      <n-button v-else quaternary :render-icon="icon(faUser)" @click="signIn">{{
        _.gamebook.sign_in
      }}</n-button>
      <ThemeToggle />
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
  align-items: center;
  gap: 10px;
  color: var(--text);
  font-size: 1.3rem;
  text-decoration: none;
  white-space: nowrap;
}

.brand-icon {
  color: var(--primary-text);
  font-size: 1.6rem;
}

.tools {
  display: flex;
  flex: 1;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
}
</style>
