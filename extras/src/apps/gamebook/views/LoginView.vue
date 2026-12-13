<script setup>
import { storeToRefs } from "pinia"
import { watchEffect } from "vue"
import { useRoute, useRouter } from "vue-router"
import LoginForm from "@/common/components/LoginForm.vue"
import { useAuthStore } from "@/common/data/auth.js"

const route = useRoute()
const router = useRouter()
const { isAuthenticated } = storeToRefs(useAuthStore())

watchEffect(() => {
  if (isAuthenticated.value) router.replace(route.query.next ?? { name: "gamebook" })
})
</script>

<template>
  <LoginForm v-if="!isAuthenticated" />
</template>
