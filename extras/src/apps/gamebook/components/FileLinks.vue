<script setup>
import { NButton, NFlex } from "naive-ui"
import { faFile, faTrash } from "@fortawesome/free-solid-svg-icons"
import { icon } from "@/common/composables/render.js"

defineProps({ files: Array, removable: Boolean })
defineEmits(["remove"])
</script>

<template>
  <n-flex :size="8">
    <n-flex v-for="file in files" :key="file.id" :size="0" :wrap="false">
      <n-button
        tag="a"
        :href="file.url"
        target="_blank"
        size="small"
        :render-icon="icon(faFile)"
        >{{ file.name }}</n-button
      >
      <n-button
        v-if="removable"
        size="small"
        :render-icon="icon(faTrash)"
        :aria-label="file.name"
        @click="$emit('remove', file)"
      />
    </n-flex>
  </n-flex>
</template>
