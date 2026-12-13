<script setup>
import {
  NBadge,
  NButton,
  NEmpty,
  NFlex,
  NH1,
  NInput,
  NPagination,
  NSelect,
  NSpin,
} from "naive-ui"
import { FontAwesomeIcon } from "@fortawesome/vue-fontawesome"
import { faFilter, faPlus, faSearch } from "@fortawesome/free-solid-svg-icons"
import { refDebounced } from "@vueuse/core"
import { storeToRefs } from "pinia"
import { computed, ref, watch } from "vue"
import GameCard from "@/apps/gamebook/components/GameCard.vue"
import GameFiltersDrawer from "@/apps/gamebook/components/GameFiltersDrawer.vue"
import { useGameFilters } from "@/apps/gamebook/composables/gameFilters.js"
import { gamesApi, useGamebookOptionsStore } from "@/apps/gamebook/data/games.js"
import { icon } from "@/common/composables/render.js"
import { handleAxiosError } from "@/common/composables/setup.js"
import { _ } from "@/common/composables/translations.js"

const PAGE_SIZE = 24

const optionsStore = useGamebookOptionsStore()
const { categories } = storeToRefs(optionsStore)
optionsStore.load().catch(handleAxiosError(_.value.gamebook.load_error))

const { filters, setFilters, page, setPage, activeCount, params } = useGameFilters()

const search = ref(filters.value.search ?? "")
const debouncedSearch = refDebounced(search, 400)
watch(debouncedSearch, value => setFilters({ search: value || null }))

const orderOptions = computed(() =>
  ["newest", "favourite"].map(order => ({
    value: order,
    label: _.value.gamebook[`order_${order}`],
  })),
)

const games = ref(null)
const count = ref(0)
const loading = ref(false)
let latest

watch(
  params,
  async value => {
    loading.value = true
    const request = (latest = gamesApi.list({ ...value, page_size: PAGE_SIZE }))
    try {
      const data = await request
      if (request !== latest) return
      games.value = data.results
      count.value = data.count
    } catch (error) {
      handleAxiosError(_.value.gamebook.load_error)(error)
    } finally {
      if (request === latest) loading.value = false
    }
  },
  { immediate: true },
)

const drawerOpen = ref(false)
</script>

<template>
  <n-flex vertical :size="22">
    <div class="title-row">
      <n-h1>{{ _.gamebook.games }}</n-h1>
      <n-flex align="center" justify="end" :size="10" style="flex: 1">
        <n-input
          v-model:value="search"
          :placeholder="_.gamebook.search_placeholder"
          clearable
          style="min-width: 200px; flex: 0 1 300px"
        >
          <template #prefix><font-awesome-icon :icon="faSearch" /></template>
        </n-input>
        <n-select
          :value="filters.order ?? 'newest'"
          :options="orderOptions"
          :aria-label="_.gamebook.order"
          style="width: 170px"
          @update:value="
            order => setFilters({ order: order === 'newest' ? null : order })
          "
        />
        <n-badge :value="activeCount" :show="activeCount > 0" :offset="[-6, 4]">
          <n-button :render-icon="icon(faFilter)" @click="drawerOpen = true">{{
            _.common.filters
          }}</n-button>
        </n-badge>
        <n-button
          type="primary"
          :render-icon="icon(faPlus)"
          @click="$router.push({ name: 'gamebook-create' })"
          >{{ _.gamebook.create }}</n-button
        >
      </n-flex>
    </div>

    <n-spin :show="loading">
      <n-empty v-if="games?.length === 0" :description="_.gamebook.no_results" />
      <div class="card-grid" style="margin-bottom: 22px">
        <GameCard
          v-for="game in games"
          :key="game.id"
          :game="game"
          :categories="categories"
        />
      </div>
      <n-flex v-if="count > PAGE_SIZE" justify="center">
        <n-pagination
          :page="page"
          :page-size="PAGE_SIZE"
          :item-count="count"
          @update:page="setPage"
        />
      </n-flex>
    </n-spin>

    <GameFiltersDrawer v-model:show="drawerOpen" />
  </n-flex>
</template>
