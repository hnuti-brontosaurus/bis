import { computed } from "vue"
import { createSharedComposable, useLocalStorage } from "@vueuse/core"
import { translationsApi } from "@/common/data/translations.js"
import { handleAxiosError } from "@/common/composables/setup.js"

const translations = useLocalStorage(
  "translations",
  {
    string_translations: {
      generic: {},
      extras: {
        common: {},
      },
    },
    model_translations: {},
  },
  { mergeDefaults: true },
)

// A model field is translated either as its label or as [label, hint]; the
// hint is looked up as `<field>_hint`.
const HINT = "_hint"
const modelField = (fields, key) => {
  if (key.endsWith(HINT)) {
    const value = fields[key.slice(0, -HINT.length)]
    return Array.isArray(value) ? value[1] : ""
  }
  const value = fields[key]
  return Array.isArray(value) ? value[0] : value
}

export const _ = computed(() => {
  const data = {}

  Object.entries(translations.value.model_translations).forEach(
    ([model_name, model_data]) => {
      model_data.fields ??= {}
      model_data.fields.class = model_data.name
      model_data.fields.plural = model_data.name_plural || model_data.name
      data[model_name] = new Proxy(
        {},
        {
          get: (_, key) =>
            modelField(model_data.fields, key) ??
            (translations.value.string_translations.extras.common[key] ||
              translations.value.string_translations.generic[key] ||
              `${model_name}.${key}`),
        },
      )
    },
  )
  Object.entries(translations.value.string_translations.extras ?? {}).forEach(
    ([group, items]) => {
      data[group] = new Proxy(
        {},
        {
          get: (_, key) =>
            items?.[key] ||
            translations.value.string_translations.extras.common[key] ||
            translations.value.string_translations.generic[key] ||
            `${group}.${key}`,
        },
      )
    },
  )

  return new Proxy(data, {
    get: (_, key) =>
      data[key] || new Proxy({}, { get: (_, subkey) => `${key}.${subkey}` }),
  })
})

export const useTranslations = createSharedComposable(() => {
  translationsApi
    .fetch()
    .then(data => (translations.value = data))
    .catch(handleAxiosError("Failed to fetch translations"))
})

export const translatedKey =
  (prefix = "common") =>
  key => {
    return { key, label: _.value[prefix][key] }
  }
