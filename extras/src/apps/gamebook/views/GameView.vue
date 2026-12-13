<script setup>
import { NButton, NFlex, NH2, NH3, NSpin, NTag, useDialog } from "naive-ui"
import { faPen, faTrash } from "@fortawesome/free-solid-svg-icons"
import { storeToRefs } from "pinia"
import { computed, ref, watch } from "vue"
import { useRouter } from "vue-router"
import FileLinks from "@/apps/gamebook/components/FileLinks.vue"
import GameComments from "@/apps/gamebook/components/GameComments.vue"
import FavouriteButton from "@/apps/gamebook/components/FavouriteButton.vue"
import {
  CATEGORY_FIELDS,
  chosenCategories,
  noteOf,
} from "@/apps/gamebook/data/categories.js"
import { gamesApi, useGamebookOptionsStore } from "@/apps/gamebook/data/games.js"
import AppPage from "@/common/components/AppPage.vue"
import HtmlText from "@/common/components/HtmlText.vue"
import { icon } from "@/common/composables/render.js"
import { handleAxiosError } from "@/common/composables/setup.js"
import { _ } from "@/common/composables/translations.js"
import { useAuthStore } from "@/common/data/auth.js"

const HTML_FIELDS = ["goal", "motivation", "description", "material", "notes"]

const props = defineProps({ id: Number })

const router = useRouter()
const dialog = useDialog()
const { isAuthenticated } = storeToRefs(useAuthStore())
const optionsStore = useGamebookOptionsStore()
const { categories } = storeToRefs(optionsStore)
optionsStore.load().catch(handleAxiosError(_.value.gamebook.load_error))

const game = ref(null)
watch(
  () => props.id,
  async id => {
    game.value = null
    try {
      game.value = await gamesApi.get(id)
    } catch (error) {
      handleAxiosError(_.value.gamebook.load_error)(error)
    }
  },
  { immediate: true },
)

const facts = computed(() =>
  CATEGORY_FIELDS.map(field => ({
    field,
    categories: chosenCategories(categories.value, field, game.value),
    note: game.value[noteOf(field)],
  })),
)
const tags = computed(() => chosenCategories(categories.value, "tags", game.value))
const createdAt = computed(() =>
  new Date(game.value.created_at).toLocaleDateString("cs"),
)

const remove = () =>
  dialog.warning({
    title: _.value.gamebook.delete_confirm,
    content: game.value.name,
    positiveText: _.value.gamebook.delete,
    negativeText: _.value.common.back,
    onPositiveClick: async () => {
      try {
        await gamesApi.remove(game.value.id)
        router.push({ name: "gamebook" })
      } catch (error) {
        handleAxiosError(_.value.gamebook.action_error)(error)
      }
    },
  })
</script>

<template>
  <n-spin v-if="!game" style="min-height: 10rem" />
  <AppPage v-else :title="game.name">
    <template #actions>
      <FavouriteButton v-if="isAuthenticated" v-model:game="game" />
      <template v-if="game.can_edit">
        <n-button
          :render-icon="icon(faPen)"
          @click="router.push({ name: 'gamebook-edit', params: { id: game.id } })"
          >{{ _.gamebook.edit }}</n-button
        >
        <n-button type="error" ghost :render-icon="icon(faTrash)" @click="remove">{{
          _.gamebook.delete
        }}</n-button>
      </template>
    </template>
    <template #extra>
      <n-flex :size="6">
        <n-tag v-if="!game.is_public" type="warning" size="small">{{
          _.gamebook.private
        }}</n-tag>
        <n-tag v-if="game.is_original" size="small">{{ _.gamebook.original }}</n-tag>
        <n-tag v-for="tag in tags" :key="tag.slug" size="small">{{ tag.name }}</n-tag>
      </n-flex>
      <n-flex class="muted" :size="16">
        <span>{{ game.contributor.name }}</span>
        <span v-if="game.administration_unit_name">{{
          game.administration_unit_name
        }}</span>
        <span>{{ createdAt }}</span>
        <span :title="_.Game.favourites">⭐ {{ game.favourites_count }}</span>
      </n-flex>
    </template>

    <div class="facts">
      <div v-for="fact in facts" :key="fact.field" class="fact panel">
        <div class="muted small">{{ _.Game[fact.field] }}</div>
        <div v-for="category in fact.categories" :key="category.slug">
          {{ category.emoji }} {{ category.name }}
        </div>
        <div v-if="fact.note" class="small note">{{ fact.note }}</div>
      </div>
    </div>

    <div class="columns">
      <section class="panel">
        <n-h2>{{ _.gamebook.section_description }}</n-h2>
        <p>{{ game.short_description }}</p>
        <template v-for="field in HTML_FIELDS" :key="field">
          <template v-if="game[field]">
            <n-h3>{{ _.Game[field] }}</n-h3>
            <HtmlText :html="game[field]" />
          </template>
        </template>
        <template v-if="game.origin">
          <n-h3>{{ _.Game.origin }}</n-h3>
          <p class="origin">{{ game.origin }}</p>
        </template>
        <template v-if="game.files.length">
          <n-h3>{{ _.gamebook.files }}</n-h3>
          <FileLinks :files="game.files" />
        </template>
      </section>
      <section class="panel">
        <n-h2>{{ _.gamebook.comments }}</n-h2>
        <GameComments :game-id="game.id" />
      </section>
    </div>
  </AppPage>
</template>

<style scoped>
.facts {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(190px, 100%), 1fr));
  gap: 12px;
}

.fact {
  gap: 2px;
  padding: 12px 14px;
}

.note {
  margin-top: 4px;
  color: var(--muted);
  white-space: pre-line;
}

.origin {
  white-space: pre-line;
}
</style>
