<script setup>
import { NButton } from "naive-ui"
import { faStar } from "@fortawesome/free-regular-svg-icons"
import { faStar as faStarSolid } from "@fortawesome/free-solid-svg-icons"
import { gamesApi } from "@/apps/gamebook/data/games.js"
import { icon } from "@/common/composables/render.js"
import { handleAxiosError } from "@/common/composables/setup.js"
import { _ } from "@/common/composables/translations.js"

const game = defineModel("game", { type: Object })

const flip = async () => {
  try {
    game.value = await gamesApi.setFavourite(game.value.id, !game.value.is_favourite)
  } catch (error) {
    handleAxiosError(_.value.gamebook.action_error)(error)
  }
}
</script>

<template>
  <n-button
    :type="game.is_favourite ? 'primary' : 'default'"
    :secondary="game.is_favourite"
    :title="_.gamebook.favourite_toggle"
    :aria-label="_.gamebook.favourite_toggle"
    :aria-pressed="game.is_favourite"
    :render-icon="icon(game.is_favourite ? faStarSolid : faStar)"
    @click="flip"
  />
</template>
