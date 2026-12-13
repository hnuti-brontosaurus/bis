<script setup>
import {
  NButton,
  NButtonGroup,
  NCollapse,
  NCollapseItem,
  NDivider,
  NDynamicInput,
  NFlex,
  NH6,
  NInput,
} from "naive-ui"
import { toValue } from "vue"
import {
  faArrowDown,
  faArrowUp,
  faTrash,
  faPlus,
  faComment,
  faLayerGroup,
  faCircleQuestion,
} from "@fortawesome/free-solid-svg-icons"

import { _ } from "@/common/composables/translations.js"
import { icon } from "@/common/composables/render.js"
import { SHOW_COMMENT, SHOW_DETAILS } from "@/common/composables/expandFlags.js"
import IngredientInput from "@/apps/cookbook/components/form/IngredientInput.vue"
import StepsInput from "@/apps/cookbook/components/form/StepsInput.vue"
import TipsInput from "@/apps/cookbook/components/form/TipsInput.vue"
import {
  addPart,
  isPartHeading,
  movePart,
} from "@/apps/cookbook/data/ingredientParts.js"

defineProps({ input: Object })
const rows = defineModel("rows")

const toggleFlag = (row, flag) => (row[flag] = !row[flag])
const isShown = (row, flag) => !!row?.[flag]
const ingredientHasContent = row => !!row?.comment || !!row?.photos?.length
const rowLabel = (input, index) => {
  if (input.key === "ingredients" && isPartHeading(rows.value[index]))
    return _.value.section.part
  const partStart = rows.value.findLastIndex(
    (row, i) => i < index && isPartHeading(row),
  )
  return `${index - partStart}. ${_.value.section[input.key]}`
}
const moveRow = (input, direction, index, move) => {
  if (input.key === "ingredients" && isPartHeading(rows.value[index]))
    movePart(rows.value, index, direction)
  else move(direction, index)
}
const stepHasContent = row => !!row?.description || !!row?.photos?.length
const optionalLabel = input =>
  _.value[input.key === "steps" ? "RecipeStep" : "RecipeIngredient"].is_optional
</script>

<template>
  <n-collapse>
    <n-collapse-item>
      <template #header>
        <n-h6 v-if="input.title" :style="{ margin: '6px 0' }">{{ input.title }}</n-h6>
      </template>
      <slot name="start" />
      <n-dynamic-input
        v-model:value="rows"
        show-sort-button
        v-bind="input.extra"
        :on-create="() => (input.key === 'steps' ? { [SHOW_DETAILS]: true } : {})"
        item-style="align-items: center; flex-direction: column-reverse;"
        :create-button-props="{ size: 'small', 'render-icon': icon(faPlus) }"
      >
        <template #create-button-default>&nbsp;</template>
        <template #default="{ value, index }">
          <n-flex vertical style="width: 100%">
            <n-input
              v-if="input.key === 'ingredients' && isPartHeading(value)"
              v-model:value="value.name"
              :placeholder="_.edit_recipe.part_placeholder"
              :maxlength="63"
              show-count
              class="part-heading"
            />
            <IngredientInput
              :index="index"
              :value="value"
              :show-comment="isShown(value, SHOW_COMMENT)"
              :convert-on-unit-change="toValue(input.convert_on_unit_change)"
              v-else-if="input.key === 'ingredients'"
            />
            <StepsInput
              :index="index"
              :value="value"
              :show-details="isShown(value, SHOW_DETAILS)"
              v-if="input.key === 'steps'"
            />
            <TipsInput :index="index" :value="value" v-if="input.key === 'tips'" />
            <n-flex v-if="index + 1 === rows.length" :wrap="false">
              <n-button
                @click="
                  () => rows.push(input.key === 'steps' ? { [SHOW_DETAILS]: true } : {})
                "
                ghost
                dashed
                :render-icon="icon(faPlus)"
                size="small"
                style="flex-grow: 1"
              ></n-button>
              <n-button
                v-if="input.key === 'ingredients'"
                @click="addPart(rows)"
                ghost
                dashed
                :render-icon="icon(faLayerGroup)"
                size="small"
                >{{
                  rows.some(isPartHeading)
                    ? _.edit_recipe.add_part
                    : _.edit_recipe.split_into_parts
                }}</n-button
              >
            </n-flex>
          </n-flex>
        </template>
        <template #action="{ index, create, remove, move }">
          <n-flex style="width: 100%" :wrap="false">
            <n-divider title-placement="left">{{ rowLabel(input, index) }}</n-divider>
            <n-button-group style="margin-left: 1rem; align-items: center">
              <n-button
                @click="() => remove(index)"
                :render-icon="icon(faTrash)"
                size="tiny"
              />
              <n-button
                @click="moveRow(input, 'up', index, move)"
                :render-icon="icon(faArrowUp)"
                size="tiny"
              />
              <n-button
                @click="moveRow(input, 'down', index, move)"
                :render-icon="icon(faArrowDown)"
                size="tiny"
              />
              <n-button
                @click="() => create(index)"
                :render-icon="icon(faPlus)"
                size="tiny"
              />
              <n-button
                v-if="input.key === 'ingredients' && !isPartHeading(rows[index])"
                @click="toggleFlag(rows[index], SHOW_COMMENT)"
                :render-icon="icon(faComment)"
                :type="ingredientHasContent(rows[index]) ? 'primary' : 'default'"
                size="tiny"
              />
              <n-button
                v-if="input.key === 'steps'"
                @click="toggleFlag(rows[index], SHOW_DETAILS)"
                :render-icon="icon(faComment)"
                :type="stepHasContent(rows[index]) ? 'primary' : 'default'"
                size="tiny"
              />
              <n-button
                v-if="
                  input.key === 'steps' ||
                  (input.key === 'ingredients' && !isPartHeading(rows[index]))
                "
                @click="toggleFlag(rows[index], 'is_optional')"
                :render-icon="icon(faCircleQuestion)"
                :type="rows[index].is_optional ? 'primary' : 'default'"
                :title="optionalLabel(input)"
                size="tiny"
              />
            </n-button-group>
          </n-flex>
        </template>
      </n-dynamic-input>
    </n-collapse-item>
  </n-collapse>
</template>

<style scoped>
.part-heading :deep(input) {
  font-weight: 600;
}
</style>
