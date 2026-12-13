<script setup>
import { RouterView } from "vue-router"
import { useSetup } from "@/common/composables/setup.js"
import { useTranslations } from "@/common/composables/translations.js"
import { useAuthStore } from "@/common/data/auth.js"

useSetup()
useTranslations()
useAuthStore().whoami()
</script>

<template>
  <RouterView />
</template>
