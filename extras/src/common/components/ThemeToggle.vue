<script setup>
import { NButton } from "naive-ui"
import { faMoon } from "@fortawesome/free-solid-svg-icons"
import { icon } from "@/common/composables/render.js"
import { settings, useDarkTheme } from "@/common/composables/settings.js"
import { _ } from "@/common/composables/translations.js"

// Font Awesome's solid sun reads as a cog at header size, so the rays are
// drawn as separate strokes here.
const faSun = {
  prefix: "fas",
  iconName: "sun-rays",
  icon: [
    24,
    24,
    [],
    "",
    "M12 7.5a4.5 4.5 0 1 0 0 9 4.5 4.5 0 0 0 0-9zM11 1h2v4h-2zM11 19h2v4h-2zM1 11h4v2H1zM19 11h4v2h-4zM4.22 5.64l1.42-1.42 2.83 2.83-1.42 1.42zM18.36 4.22l1.42 1.42-2.83 2.83-1.42-1.42zM4.22 18.36l2.83-2.83 1.42 1.42-2.83 2.83zM19.78 18.36l-1.42 1.42-2.83-2.83 1.42-1.42z",
  ],
}

const toggleDarkTheme = () => {
  settings.value.darkTheme = !useDarkTheme.value
}
</script>

<template>
  <n-button
    :render-icon="icon(useDarkTheme ? faSun : faMoon)"
    :title="_.profile.dark_theme"
    :aria-label="_.profile.dark_theme"
    :aria-pressed="useDarkTheme"
    quaternary
    @click="toggleDarkTheme"
  />
</template>
