<script setup>
import { computed } from "vue"
import { useRouter } from "vue-router"
import { NButton, useMessage } from "naive-ui"

import AppIcon from "@/components/app/AppIcon.vue"
import { APP_PATH } from "@/config.js"
import { linkRoute } from "@/data/manage.js"

const props = defineProps({
  token: { type: String, required: true },
  areaName: { type: String, required: true },
})

// budky.brontosaurus.cz redirects to /budky/ on the production host
const PUBLIC_URL =
  import.meta.env.VITE_ENVIRONMENT === "prod"
    ? "https://budky.brontosaurus.cz"
    : window.location.origin + APP_PATH

const message = useMessage()
const router = useRouter()
const url = computed(
  () => PUBLIC_URL + router.resolve(linkRoute(props.token, props.areaName)).fullPath,
)

const copy = async () => {
  await navigator.clipboard.writeText(url.value)
  message.success("Odkaz je zkopírovaný, pošli ho dobrovolníkům.")
}
</script>

<template>
  <n-button size="small" data-testid="batch-link" :data-url="url" @click="copy">
    <template #icon><AppIcon name="link" /></template>
    Odkaz pro dobrovolníky
  </n-button>
</template>
