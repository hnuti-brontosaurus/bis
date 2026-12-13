import { computed } from "vue"
import { useRoute, useRouter } from "vue-router"
import { CATEGORY_FIELDS } from "@/apps/gamebook/data/categories.js"

const LIST_FILTERS = ["tags", ...CATEGORY_FIELDS]
const TOGGLE_FILTERS = ["mine", "favourite", "is_original"]
const VALUE_FILTERS = [
  "search",
  "order",
  "created_after",
  "created_before",
  "contributor",
  "administration_unit",
]

// The list's filters live in the URL, so a filtered list can be linked and
// going back to it from a game keeps them. Lists are comma-separated, as the
// API takes them.
export const useGameFilters = () => {
  const route = useRoute()
  const router = useRouter()

  const filters = computed(() => {
    const query = route.query
    return {
      ...Object.fromEntries(VALUE_FILTERS.map(name => [name, query[name] ?? null])),
      ...Object.fromEntries(TOGGLE_FILTERS.map(name => [name, query[name] === "true"])),
      ...Object.fromEntries(
        LIST_FILTERS.map(name => [name, query[name] ? query[name].split(",") : []]),
      ),
    }
  })

  const page = computed(() => Number(route.query.page ?? 1))

  const toQuery = values =>
    Object.fromEntries(
      Object.entries(values)
        .map(([name, value]) => [name, Array.isArray(value) ? value.join(",") : value])
        .filter(([, value]) => value !== null && value !== "" && value !== false),
    )

  const setFilters = changes =>
    router.replace({ query: toQuery({ ...filters.value, ...changes }) })

  const setPage = number =>
    router.replace({ query: { ...route.query, page: number > 1 ? number : undefined } })

  const activeCount = computed(
    () =>
      Object.keys(toQuery(filters.value)).filter(
        name => !["search", "order"].includes(name),
      ).length,
  )

  const params = computed(() => ({ ...toQuery(filters.value), page: page.value }))

  return { filters, setFilters, page, setPage, activeCount, params }
}
