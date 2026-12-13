<script setup>
import {
  NInputGroup,
  NSelect,
  NInputNumber,
  NButton,
  NCollapseTransition,
  useDialog,
} from "naive-ui"
import GenericForm from "@/common/components/GenericForm.vue"
import { useIngredientsStore } from "@/apps/cookbook/data/ingredients.js"
import { useUnitsStore } from "@/apps/cookbook/data/units.js"
import { storeOptions } from "@/common/data/helpers.js"
import { _ } from "@/common/composables/translations.js"
import { computed, onMounted, ref, watch } from "vue"
import { handleAxiosError } from "@/common/composables/setup.js"
import {
  convertAmount,
  isUnitAllowed,
  pluralizeUnit,
  SPECIAL_UNIT_GRAMS,
} from "@/apps/cookbook/data/unitConversion.js"

const ingredientsStore = useIngredientsStore()
const unitsStore = useUnitsStore()

const value = defineModel("value")
const props = defineProps({
  index: Number,
  showComment: Boolean,
  convertOnUnitChange: Boolean,
})
const dialog = useDialog()
const loading = ref(false)

const commentInputs = [
  {
    type: "html",
    key: "comment",
    hide_label: true,
    span: 1,
  },
  { type: "images", key: "photos", span: 1 },
]

const ingredientOptions = storeOptions(ingredientsStore)

const selectedIngredient = computed(
  () => ingredientsStore.byId[value.value.ingredient_id],
)

/**
 * Hide units that can't be converted to/from grams for this ingredient.
 * If no ingredient is picked yet, show every unit so the user isn't blocked.
 * Special piece units (clove, bulb, …) only appear for the ingredients that
 * declare them in SPECIAL_UNIT_GRAMS. The currently-selected unit is always
 * included even if it fails the filter — otherwise n-select would render the
 * raw unit_id as the label and the user couldn't see what they're switching from.
 */
const unitOptions = computed(() => {
  const all = unitsStore.list
  const ingredient = selectedIngredient.value
  const specialSlugs = new Set(
    Object.values(SPECIAL_UNIT_GRAMS).flatMap(m => Object.keys(m)),
  )
  const visible = ingredient
    ? all.filter(u => isUnitAllowed(u, ingredient) || u.id === value.value.unit_id)
    : all.filter(u => !specialSlugs.has(u.slug) || u.id === value.value.unit_id)
  return visible.map(u => ({
    label: pluralizeUnit(value.value.amount, u),
    value: u.id,
  }))
})

onMounted(() => {
  if (value.value.amount == null) value.value.amount = 1
})

watch(selectedIngredient, ingredient => {
  if (!ingredient || value.value.unit_id != null) return
  const slug = ingredient.state === "liquid" ? "milliliter" : "grams"
  const fallbackUnit = unitsStore.list.find(u => u.slug === slug)
  if (fallbackUnit) value.value.unit_id = fallbackUnit.id
})

// Handled on the select's update rather than by watching unit_id: rows are
// rendered by index, so after a reorder this component's unit_id changes to
// another row's without the user picking anything.
const changeUnit = unitId => {
  if (props.convertOnUnitChange) {
    const converted = convertAmount(
      value.value.amount,
      unitsStore.byId[value.value.unit_id],
      unitsStore.byId[unitId],
      selectedIngredient.value,
    )
    if (converted != null) value.value.amount = converted
  }
  value.value.unit_id = unitId
}

const input = ref("")
const isNew = computed(() => {
  const name = input.value.trim().toLowerCase()
  return (
    name.length > 0 &&
    !ingredientsStore.list.some(item => item.name.toLowerCase() === name)
  )
})
const fallback = () => ({ label: `${_.value.ingredients.new}: ${input.value}` })

const createIngredient = () => {
  dialog.create({
    title: _.value.ingredients.create_title,
    content: _.value.ingredients.create_content,
    positiveText: _.value.ingredients.create,
    negativeText: _.value.ingredients.go_back,
    onPositiveClick: async () => {
      loading.value = true
      try {
        const created = await ingredientsStore.save({ name: input.value })
        value.value.ingredient_id = created.id
      } catch (e) {
        handleAxiosError(_.value.ingredients.upsert_error)(e)
      } finally {
        loading.value = false
      }
    },
  })
}
</script>

<template>
  <n-input-group>
    <n-select
      v-model:value="value.ingredient_id"
      :options="ingredientOptions"
      filterable
      :clearable="false"
      placeholder=""
      show-on-focus
      :fallback-option="fallback"
      :loading="loading"
      @search="v => (input = v)"
    >
      <template #action>
        <n-button
          v-if="isNew"
          text
          style="width: 100%; justify-content: flex-start"
          @click="createIngredient"
          >{{ _.ingredients.new }}: {{ input }}</n-button
        >
      </template>
      <template #empty>
        <div class="input_empty_hide"></div>
      </template>
    </n-select>
    <n-input-number
      v-model:value="value.amount"
      :show-button="false"
      :format="v => (v != null ? String(Math.round(v * 100) / 100) : '')"
      :parse="parseFloat"
    />
    <n-select
      :value="value.unit_id"
      @update:value="changeUnit"
      :options="unitOptions"
      filterable
      :clearable="false"
      placeholder=""
      show-on-focus
    />
  </n-input-group>
  <n-collapse-transition :show="showComment">
    <GenericForm
      v-model:data="value"
      :inputs="commentInputs"
      group="RecipeIngredient"
      :path_prefix="`ingredients[${props.index}]`"
    />
  </n-collapse-transition>
</template>

<style scoped>
.n-base-select-menu__empty {
  display: none;
}
</style>
