<script setup>
import {
  NButton,
  NCheckbox,
  NDatePicker,
  NDrawer,
  NDrawerContent,
  NFlex,
  NFormItem,
  NSelect,
} from "naive-ui"
import { storeToRefs } from "pinia"
import { computed } from "vue"
import { useGameFilters } from "@/apps/gamebook/composables/gameFilters.js"
import { CATEGORY_FIELDS, categoryOptions } from "@/apps/gamebook/data/categories.js"
import { useGamebookOptionsStore } from "@/apps/gamebook/data/games.js"
import { _ } from "@/common/composables/translations.js"
import { useAuthStore } from "@/common/data/auth.js"

const show = defineModel("show", { type: Boolean })

const { filters, setFilters } = useGameFilters()
const { isAuthenticated } = storeToRefs(useAuthStore())
const { categories, administrationUnits, contributors } = storeToRefs(
  useGamebookOptionsStore(),
)

const toggles = computed(() => [
  ...(isAuthenticated.value ? ["mine", "favourite"] : []),
  "is_original",
])

const toOptions = rows => rows.map(row => ({ value: String(row.id), label: row.name }))

const clear = () =>
  setFilters(
    Object.fromEntries(
      Object.entries(filters.value)
        .filter(([name]) => !["search", "order"].includes(name))
        .map(([name, value]) => [name, Array.isArray(value) ? [] : null]),
    ),
  )
</script>

<template>
  <n-drawer v-model:show="show" :width="380" placement="right">
    <n-drawer-content :title="_.common.filters" closable>
      <n-flex vertical :size="4">
        <n-checkbox
          v-for="name in toggles"
          :key="name"
          :checked="filters[name]"
          @update:checked="value => setFilters({ [name]: value })"
          >{{ _.gamebook[name] }}</n-checkbox
        >
      </n-flex>
      <n-form-item :label="_.Game.contributor" style="margin-top: 16px">
        <n-select
          :value="filters.contributor"
          :options="toOptions(contributors)"
          clearable
          filterable
          @update:value="value => setFilters({ contributor: value })"
        />
      </n-form-item>
      <n-form-item :label="_.Game.administration_unit">
        <n-select
          :value="filters.administration_unit"
          :options="toOptions(administrationUnits)"
          clearable
          filterable
          @update:value="value => setFilters({ administration_unit: value })"
        />
      </n-form-item>
      <n-form-item
        v-for="field in ['tags', ...CATEGORY_FIELDS]"
        :key="field"
        :label="_.Game[field]"
      >
        <n-select
          :value="filters[field]"
          :options="categoryOptions(categories[field])"
          multiple
          clearable
          @update:value="value => setFilters({ [field]: value })"
        />
      </n-form-item>
      <n-form-item :label="_.gamebook.created_after">
        <n-date-picker
          :formatted-value="filters.created_after"
          value-format="yyyy-MM-dd"
          type="date"
          clearable
          @update:formatted-value="value => setFilters({ created_after: value })"
        />
      </n-form-item>
      <n-form-item :label="_.gamebook.created_before">
        <n-date-picker
          :formatted-value="filters.created_before"
          value-format="yyyy-MM-dd"
          type="date"
          clearable
          @update:formatted-value="value => setFilters({ created_before: value })"
        />
      </n-form-item>
      <template #footer>
        <n-button @click="clear">{{ _.common.clear }}</n-button>
      </template>
    </n-drawer-content>
  </n-drawer>
</template>
