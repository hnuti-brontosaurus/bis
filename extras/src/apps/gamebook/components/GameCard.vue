<script setup>
import { NCard, NFlex, NTag } from "naive-ui"
import { FontAwesomeIcon } from "@fortawesome/vue-fontawesome"
import { faEyeSlash, faStar } from "@fortawesome/free-solid-svg-icons"
import { computed } from "vue"
import { useRouter } from "vue-router"
import { chosenCategories } from "@/apps/gamebook/data/categories.js"
import { _ } from "@/common/composables/translations.js"

const props = defineProps({ game: Object, categories: Object })
const router = useRouter()

const facts = computed(() =>
  [
    "physical_category",
    "mental_category",
    "game_length_category",
    "participant_age_category",
  ].flatMap(field => chosenCategories(props.categories, field, props.game)),
)
const tags = computed(() => chosenCategories(props.categories, "tags", props.game))
</script>

<template>
  <n-card
    hoverable
    class="game-card"
    @click="router.push({ name: 'gamebook-game', params: { id: game.id } })"
  >
    <template #header>
      <router-link
        :to="{ name: 'gamebook-game', params: { id: game.id } }"
        class="game-name"
        @click.stop
        >{{ game.name }}</router-link
      >
      <div class="contributor">{{ game.contributor.name }}</div>
    </template>
    <template #header-extra>
      <n-flex :size="8" class="marks">
        <font-awesome-icon
          v-if="!game.is_public"
          :icon="faEyeSlash"
          :title="_.gamebook.private"
        />
      </n-flex>
    </template>
    <p class="description">{{ game.short_description }}</p>
    <n-flex :size="6">
      <span v-for="fact in facts" :key="fact.slug" class="fact" :title="fact.name">
        {{ fact.emoji }} {{ fact.name }}
      </span>
    </n-flex>
    <template #footer>
      <n-flex justify="space-between" align="center" :wrap="false">
        <n-flex :size="6">
          <n-tag v-for="tag in tags" :key="tag.slug" size="small">{{ tag.name }}</n-tag>
        </n-flex>
        <n-flex :size="12" class="counts" :wrap="false">
          <span :title="_.Game.favourites"
            ><font-awesome-icon :icon="faStar" /> {{ game.favourites_count }}</span
          >
        </n-flex>
      </n-flex>
    </template>
  </n-card>
</template>

<style scoped>
.game-card {
  height: 100%;
  cursor: pointer;
}

.game-name {
  color: inherit;
  text-decoration: none;
}

.contributor {
  margin-top: 4px;
  color: var(--muted);
  font-family: var(--font-body);
  font-size: 0.85em;
  font-weight: 400;
}

.marks {
  color: var(--muted);
}

.description {
  margin-top: 0;
}

.fact {
  color: var(--muted);
  font-size: 0.9em;
}

.counts {
  color: var(--muted);
  font-size: 0.9em;
  white-space: nowrap;
}
</style>
