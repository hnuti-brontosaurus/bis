// Category fields of a game, in the order the game book shows them. The
// ones with a list of values take several choices.
export const CATEGORY_FIELDS = [
  "physical_category",
  "mental_category",
  "location_category",
  "participant_number_category",
  "participant_age_category",
  "game_length_category",
  "preparation_length_category",
  "material_requirement_category",
  "organizers_number_category",
]

export const MULTIPLE_CATEGORY_FIELDS = new Set([
  "tags",
  "location_category",
  "participant_number_category",
  "participant_age_category",
])

export const noteOf = field => field.replace(/_category$/, "_note")

export const categoryLabel = category => `${category.emoji} ${category.name}`

export const categoryOptions = categories =>
  (categories ?? []).map(category => ({
    value: category.slug,
    label: categoryLabel(category),
  }))

// The categories a game has in a field, whether it takes one or several.
export const chosenCategories = (categories, field, game) => {
  const slugs = [game[field]].flat()
  return (categories[field] ?? []).filter(category => slugs.includes(category.slug))
}
