<script setup>
import {
  NAlert,
  NFlex,
  NTag,
  NText,
  NButton,
  NSwitch,
  NImage,
  NImageGroup,
  NH1,
  NH2,
  useDialog,
} from "naive-ui"
import { faCopy, faPen, faTrash } from "@fortawesome/free-solid-svg-icons"
import { icon } from "@/common/composables/render.js"
import { computed, onMounted, onUnmounted, watch } from "vue"
import { useRoute, useRouter } from "vue-router"
import { storeToRefs } from "pinia"
import { useWakeLock } from "@vueuse/core"
import {
  duplicateRecipe,
  useRecipesStore,
  useRecipe,
} from "@/apps/cookbook/data/recipes.js"
import { useCopyRules } from "@/apps/cookbook/composables/copyRules.js"
import { useChefsStore } from "@/apps/cookbook/data/chefs.js"
import { useRecipeDifficultiesStore } from "@/apps/cookbook/data/recipeDifficulties.js"
import { useRecipeRequiredTimesStore } from "@/apps/cookbook/data/recipeRequiredTimes.js"
import { useRecipeTagsStore } from "@/apps/cookbook/data/recipeTags.js"
import { useIngredientsStore } from "@/apps/cookbook/data/ingredients.js"
import { useUnitsStore } from "@/apps/cookbook/data/units.js"
import { useAllergensStore } from "@/apps/cookbook/data/allergens.js"
import { useAuthStore } from "@/common/data/auth.js"
import { handleAxiosError } from "@/common/composables/setup.js"
import RecipeIngredients from "@/apps/cookbook/components/recipe/RecipeIngredients.vue"
import RecipePhotos from "@/apps/cookbook/components/recipe/RecipePhotos.vue"
import RecipeComments from "@/apps/cookbook/components/recipe/RecipeComments.vue"
import RecipeNote from "@/apps/cookbook/components/recipe/RecipeNote.vue"
import CollapseList from "@/common/components/CollapseList.vue"
import AppPage from "@/common/components/AppPage.vue"
import HtmlText from "@/common/components/HtmlText.vue"
import WithHint from "@/common/components/WithHint.vue"
import { _ } from "@/common/composables/translations.js"

const route = useRoute()
const router = useRouter()
const dialog = useDialog()
const recipesStore = useRecipesStore()
const { isChef, isEditor, chefId } = storeToRefs(useAuthStore())
const { confirmDuplicate, confirmPublish } = useCopyRules()

useChefsStore().fetchAll()
useRecipeDifficultiesStore().fetchAll()
useRecipeRequiredTimesStore().fetchAll()
useRecipeTagsStore().fetchAll()
useIngredientsStore().fetchAll()
useUnitsStore().fetchAll()
useAllergensStore().fetchAll()

const ensureLoaded = id => recipesStore.fetchOne(id)
onMounted(() => ensureLoaded(route.params.id))
watch(() => route.params.id, ensureLoaded)

const recipeId = computed(() => route.params.id)
const recipe = useRecipe(recipeId)

const {
  isSupported: wakeLockSupported,
  isActive: cookMode,
  request,
  release,
} = useWakeLock()
const toggleCookMode = async value => {
  if (value) await request("screen")
  else await release()
}
onUnmounted(() => release())

// Mirrors the backend's _can_write rule for Recipe: editor can edit any
// recipe; a chef can edit only their own.
const canEdit = computed(() => {
  if (!recipe.value) return false
  return isEditor.value || (chefId.value && recipe.value.chef_id === chefId.value)
})

const togglePublic = async value => {
  if (value && !(await confirmPublish(recipe.value))) return
  try {
    await recipesStore.save({ id: recipe.value.id, is_public: value })
  } catch (e) {
    handleAxiosError(_.value.recipes.delete_error)(e)
  }
}

// Step and tip photos follow the recipe's own, so the whole cooking can be
// browsed in one preview. Ids are per table, hence the prefixed keys.
const gallery = computed(() => [
  ...recipe.value.photos.map(({ id, photo }) => ({
    key: `recipe-${id}`,
    photo,
    alt: recipe.value.name,
  })),
  ...[
    ["step", recipe.value.steps],
    ["tip", recipe.value.tips],
  ].flatMap(([kind, rows]) =>
    rows.flatMap(row =>
      row.photos.map(({ id, photo }) => ({
        key: `${kind}-${id}`,
        photo,
        alt: row.name,
      })),
    ),
  ),
])

const facts = computed(() =>
  [
    [_.value.recipes.chef, recipe.value.chef],
    [_.value.recipes.required_time, recipe.value.required_time],
    [_.value.recipes.difficulty, recipe.value.difficulty],
  ].filter(([, item]) => item),
)

const onDuplicate = () =>
  confirmDuplicate(async () => {
    try {
      const copy = await duplicateRecipe(recipe.value.id)
      router.push({ name: "edit_recipe", params: { id: copy.id } })
    } catch (e) {
      handleAxiosError(_.value.recipes.duplicate_error)(e)
    }
  })

const onDelete = () => {
  dialog.warning({
    title: _.value.recipes.delete_title,
    content: _.value.recipes.delete_content,
    positiveText: _.value.recipes.delete,
    negativeText: _.value.common.back,
    onPositiveClick: async () => {
      try {
        await recipesStore.remove(recipe.value.id)
        router.push({ name: "recipes" })
      } catch (e) {
        handleAxiosError(_.value.recipes.delete_error)(e)
      }
    },
  })
}
</script>

<template>
  <AppPage v-if="recipe">
    <template v-if="canEdit || isChef" #actions>
      <n-switch
        v-if="canEdit"
        :value="!!recipe.is_public"
        @update:value="togglePublic"
        :round="false"
      >
        <template #checked>{{ _.recipes.is_public }}</template>
        <template #unchecked>{{ _.recipes.is_private }}</template>
      </n-switch>
      <n-button
        v-if="canEdit"
        :render-icon="icon(faPen)"
        @click="$router.push({ name: 'edit_recipe', params: { id: recipe.id } })"
        >{{ _.recipes.edit }}</n-button
      >
      <n-button v-if="isChef" :render-icon="icon(faCopy)" @click="onDuplicate">{{
        _.recipes.duplicate
      }}</n-button>
      <n-button
        v-if="canEdit"
        type="error"
        ghost
        :render-icon="icon(faTrash)"
        @click="onDelete"
        >{{ _.recipes.delete }}</n-button
      >
    </template>
    <div class="hero" :class="{ 'with-photo': gallery.length }">
      <div v-if="gallery.length" class="hero-gallery">
        <n-image-group>
          <n-image
            class="hero-photo"
            :src="gallery[0].photo.large"
            :alt="gallery[0].alt"
            object-fit="cover"
          />
          <div v-if="gallery.length > 1" class="hero-thumbnails">
            <n-image
              v-for="{ key, photo, alt } in gallery.slice(1)"
              :key="key"
              class="hero-thumbnail"
              :src="photo.small"
              :preview-src="photo.large"
              :alt="alt"
              object-fit="cover"
            />
          </div>
        </n-image-group>
      </div>
      <div class="hero-text">
        <n-flex v-if="recipe.tags.length" :size="6">
          <n-tag v-for="tag in recipe.tags" :key="tag.id" size="small">{{
            tag.name
          }}</n-tag>
        </n-flex>
        <n-h1>{{ recipe.name }}</n-h1>
        <n-text v-if="recipe.intro" tag="div" depth="3" class="prose">
          <HtmlText :html="recipe.intro" />
        </n-text>
        <div class="facts">
          <div v-for="[label, item] in facts" :key="label" class="fact">
            <div class="fact-label">{{ label }}</div>
            <div class="fact-value">{{ item.name }}</div>
          </div>
        </div>
      </div>
    </div>

    <n-alert
      v-if="recipe.allergens.length"
      type="warning"
      :title="
        _.recipes.allergen_warning + ': ' + recipe.allergens.map(a => a.name).join(', ')
      "
    />

    <div class="columns">
      <section class="panel">
        <RecipeIngredients :recipe="recipe"></RecipeIngredients>
      </section>
      <section class="panel">
        <n-flex justify="space-between" align="center" :wrap="false">
          <n-h2>{{ _.recipes.steps }}</n-h2>
          <WithHint
            v-if="wakeLockSupported"
            :hint="_.recipes.cook_mode_hint"
            :width="220"
          >
            <n-switch :value="cookMode" @update:value="toggleCookMode" :round="false">
              <template #checked>{{ _.recipes.cook_mode }}</template>
              <template #unchecked>{{ _.recipes.cook_mode }}</template>
            </n-switch>
          </WithHint>
        </n-flex>
        <n-text
          v-if="recipe.difficulty_note"
          tag="div"
          depth="3"
          class="prose difficulty-note"
        >
          <HtmlText :html="recipe.difficulty_note" />
        </n-text>
        <CollapseList :data="recipe.steps" checked-key="done" class="steps">
          <template #header="{ item, i }">
            <span class="step-number display-font" :class="{ done: item.done }">{{
              i + 1
            }}</span>
            <em v-if="item.is_optional" :class="{ muted: item.done }">{{
              item.name
            }}</em>
            <span v-else :class="{ muted: item.done }">{{ item.name }}</span>
            <n-tag
              v-if="item.is_optional"
              size="small"
              :bordered="false"
              class="optional"
            >
              {{ _.recipes.optional }}
            </n-tag>
          </template>
          <template #default="{ item }">
            <n-flex v-if="item.description || item.photos.length" vertical>
              <n-text v-if="item.description" tag="div"
                ><HtmlText :html="item.description"
              /></n-text>
              <RecipePhotos
                v-if="item.photos.length"
                :photos="item.photos"
                :alt="item.name"
              />
            </n-flex>
          </template>
        </CollapseList>
      </section>
    </div>

    <section v-if="recipe.tips.length">
      <n-h2>{{ _.recipes.tips }}</n-h2>
      <CollapseList :data="recipe.tips" class="tips">
        <template #default="{ item }">
          <n-flex vertical>
            <HtmlText :html="item.description" />
            <RecipePhotos
              v-if="item.photos.length"
              :photos="item.photos"
              :alt="item.name"
            />
          </n-flex>
        </template>
      </CollapseList>
    </section>
    <section v-if="recipe.sources">
      <n-h2>{{ _.recipes.sources }}</n-h2>
      <n-text tag="div" class="prose"><HtmlText :html="recipe.sources" /></n-text>
    </section>
    <div class="columns">
      <RecipeComments :recipe="recipe" />
      <RecipeNote :recipe="recipe" />
    </div>
  </AppPage>
</template>

<style scoped>
.hero {
  display: grid;
  gap: 28px;
  align-items: center;
}

.hero-gallery {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 0;
}

.hero-photo {
  aspect-ratio: 4 / 3;
}

.hero-thumbnails {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(72px, 1fr));
  gap: 8px;
}

.hero-thumbnail {
  aspect-ratio: 1;
}

.hero-photo,
.hero-thumbnail {
  overflow: hidden;
  border: 1px solid var(--line);
  border-radius: 4px;
  cursor: zoom-in;
}

.hero-photo :deep(img),
.hero-thumbnail :deep(img) {
  width: 100%;
  height: 100%;
}

.hero-text {
  display: flex;
  flex-direction: column;
  gap: 16px;
  min-width: 0;
}

.hero-text .n-h1 {
  margin: 0;
}

.difficulty-note {
  display: block;
  margin-bottom: 8px;
}

.prose {
  max-width: 66ch;
}

.facts {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(120px, 1fr));
  gap: 10px;
}

.fact {
  padding: 4px 12px;
  border-left: 2px solid var(--primary);
}

.fact-label {
  color: var(--muted);
  font-size: 0.74em;
  letter-spacing: 0.07em;
  text-transform: uppercase;
}

.fact-value {
  font-weight: 600;
}

.step-number {
  display: inline-grid;
  flex: none;
  place-items: center;
  width: 30px;
  height: 30px;
  margin-right: 12px;
  border-radius: 3px;
  background: var(--primary-soft);
  color: var(--primary-text);
}

.optional {
  margin-left: 8px;
  font-style: italic;
}

.step-number.done {
  background: var(--primary);
  color: var(--primary-ink);
}

.tips :deep(.n-collapse-item) {
  max-width: 66ch;
  margin: 12px 0 0;
  padding: 10px 14px;
  border: 0;
  border-left: 4px solid var(--accent);
  border-radius: 0 3px 3px 0;
  background: var(--accent-soft);
}

.tips :deep(.n-collapse-item__header) {
  padding: 0;
}

@media (min-width: 720px) {
  .hero.with-photo {
    grid-template-columns: minmax(0, 5fr) minmax(0, 6fr);
  }
}
</style>
