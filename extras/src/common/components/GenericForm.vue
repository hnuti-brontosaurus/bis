<script setup>
import {
  NAlert,
  NButton,
  NCascader,
  NCheckbox,
  NDatePicker,
  NUpload,
  NFlex,
  NFormItemGi,
  NGrid,
  NInput,
  NInputGroup,
  NInputNumber,
  NDynamicTags,
  NSelect,
  NDynamicInput,
  NH6,
  NButtonGroup,
} from "naive-ui"
import { computed, isRef, onMounted, toValue, watch } from "vue"

import {
  scrollToFirstFormError,
  textFilter,
  toValueLabel,
} from "@/common/composables/helpers.js"
import WithHint from "@/common/components/WithHint.vue"
import { _ } from "@/common/composables/translations.js"
import HtmlEditor from "@shared/components/HtmlEditor.vue"

const props = defineProps({
  inputs: Array,
  path_prefix: String,
  group: String,
  backendErrors: { type: Object, default: () => ({}) },
})
const data = defineModel("data")

// Flatten a DRF error shape into one human-readable line for the
// n-form-item feedback slot. DRF can return:
//   - "msg"                                     (string)
//   - ["msg1", "msg2"]                          (list of strings, plain field)
//   - {field: [...], non_field_errors: [...]}   (nested serializer)
//   - [{}, {field: [...]}, {}]                  (writable-nested list, parallel
//                                                to the input array)
const formatErrors = value => {
  if (value === null || value === undefined || value === "") return ""
  if (typeof value === "string") return value
  if (Array.isArray(value)) {
    return value
      .map((item, idx) => {
        const formatted = formatErrors(item)
        if (!formatted) return ""
        // Index-prefix object items so users can locate the offending row;
        // skip the prefix for plain string lists where it would just be noise.
        const isItemObject = item && typeof item === "object" && !Array.isArray(item)
        return isItemObject ? `#${idx + 1}: ${formatted}` : formatted
      })
      .filter(Boolean)
      .join(" ")
  }
  if (typeof value === "object") {
    return Object.entries(value)
      .map(([k, v]) => {
        const formatted = formatErrors(v)
        return formatted ? `${k}: ${formatted}` : ""
      })
      .filter(Boolean)
      .join(" ")
  }
  return String(value)
}
const backendErrorFor = key => formatErrors(key && props.backendErrors?.[key])

// `non_field_errors` are not bound to any input — surface them as an alert
// above the form fields. Scroll the first invalid field into view whenever
// the backend supplies a fresh error payload so users see what to fix.
const formError = computed(() => {
  const nfe = props.backendErrors?.non_field_errors
  return Array.isArray(nfe) ? nfe.join(" ") : null
})
watch(
  () => props.backendErrors,
  () => {
    if (props.backendErrors && Object.keys(props.backendErrors).length) {
      scrollToFirstFormError()
    }
  },
  { deep: true },
)
const getRule = input => {
  const rules = []
  if (input.required) {
    const config = {
      required: true,
      trigger: "input",
      message: _.value.common.required,
      key: input.key,
    }
    if (typeof input.required === "string") config.type = input.required
    if (input.type === "number") config.type = "number"
    if (
      (input.type === "select" && input.extra?.multiple) ||
      ["tags", "images"].includes(input.type)
    ) {
      config.type = "object"
      config.validator = (rule, value) => !!value.length
    }
    if (input.type === "image") config.type = "object"
    rules.push(config)
  }
  if (input.type === "image")
    rules.push({
      trigger: "change",
      validator: async (rule, value) =>
        new Promise((resolve, reject) => {
          const reader = new FileReader()

          reader.onload = () => {
            const result = reader.result
            const [, base64Data] = result.split(",")

            value.base64data = `data:${value.type};filename=${value.name};base64,${base64Data}`
            resolve()
          }
          reader.onerror = error => reject(error)

          if (value?.file) reader.readAsDataURL(value.file)
          else resolve()
        }),
    })
  if (input.rules) rules.push(...input.rules)
  return rules
}

const cascaderFilter = (pattern, option, path) => {
  return textFilter(pattern, [path], item => item.map(i => i.label)).length
}

const setDefault = input => {
  if (input.type === "checkboxes")
    input.checkboxes.forEach(item => {
      setDefaultValue(item, item.default === undefined ? false : !!item.default)
    })
  else setDefaultValue(input, input.default)

  if (
    input.type === "select" &&
    Array.isArray(toValue(input.options)) &&
    input.required
  )
    setDefaultValue(input, toValueLabel(input.options)[0]?.value)
}

const watchRefOptions = input => {
  watch(
    input.options,
    options => setDefaultValue(input, toValue(toValueLabel(options)[0]?.value)),
    { immediate: true },
  )
}
onMounted(() => {
  props.inputs.forEach(setDefault)
  props.inputs
    .filter(input => input.type === "select" && isRef(input.options) && input.required)
    .forEach(watchRefOptions)
})

const getValue = input => (input.value ? input.value.value : data.value[input.key])
const setValue = (input, value) => {
  if (!input.key) return
  if (input.value) input.value.value = value
  else data.value[input.key] = value
}
const valueExists = input => {
  const value = getValue(input)
  if (Array.isArray(value)) return true
  if (typeof value === "number") return true
  if (value === false) return true
  return value
}
const setDefaultValue = (input, value) => {
  value ??= undefined
  if (!valueExists(input)) setValue(input, value)
}

const computedValue = input =>
  computed({
    get: () => getValue(input),
    set: value => setValue(input, value),
  })

const shownInputs = computed(() =>
  props.inputs
    .filter(input => !input.only_if || input.only_if(data.value))
    .map(input => ({
      ...input,
      label:
        input.label ??
        (input.key && !input.hide_label ? _.value[props.group][input.key] : undefined),
      value: computedValue(input),
      shown_options: toValue(input.options),
      checkboxes: input.checkboxes?.map(checkbox => ({
        ...checkbox,
        value: computedValue(checkbox),
      })),
    }))
    .map(input => {
      if (input.type === "image") return { ...input, file_list: imageFileList(input) }
      if (input.type === "images")
        return { ...input, file_list: galleryFileList(input) }
      return input
    }),
)

const imageFileList = input =>
  computed({
    get: () =>
      input.value.value
        ? [
            {
              ...input.value.value,
              id: "1",
              url: input.value.value.small,
              status: "finished",
            },
          ]
        : [],
    // null, not undefined: JSON.stringify drops undefined keys, so a
    // removed photo would never reach the backend as "clear this".
    set: value => (input.value.value = value[0] ?? null),
  })

// A gallery is a list of `{ id, order, photo }` rows. A picked file is kept
// as `{ photo: <file info> }` until useRecipeSave uploads it.
const savedFileId = entry => `saved-${entry.id}`
const galleryFileList = input =>
  computed({
    get: () =>
      (input.value.value ?? []).map(entry =>
        entry.id
          ? { id: savedFileId(entry), url: entry.photo.small, status: "finished" }
          : entry.photo,
      ),
    set: files => {
      const saved = Object.fromEntries(
        (input.value.value ?? [])
          .filter(entry => entry.id)
          .map(entry => [savedFileId(entry), entry]),
      )
      input.value.value = files.map(file => saved[file.id] ?? { photo: file })
    },
  })

const prefix = computed(() => (props.path_prefix ? `${props.path_prefix}.` : ""))
const getStyle = input => (input.new_line ? { gridColumnStart: 1 } : {})
</script>

<template>
  <n-alert v-if="formError" type="error" style="margin-bottom: 1rem">{{
    formError
  }}</n-alert>
  <n-grid cols="2 s:4" x-gap="32" responsive="screen">
    <n-form-item-gi
      v-for="input in shownInputs"
      :key="input.key"
      :path="`${prefix}${input.path ?? input.key}`"
      :rule="getRule(input)"
      :show-feedback="!input.hide_feedback || !!backendErrorFor(input.key)"
      :show-label="!!input.label"
      :span="(input.span ?? 1) * 2"
      :style="getStyle(input)"
      :validation-status="backendErrorFor(input.key) ? 'error' : undefined"
      :feedback="backendErrorFor(input.key) || undefined"
      v-bind="input.item"
      require-mark-placement="left"
    >
      <template #label>
        <WithHint :hint="toValue(input.hint)">{{ input.label }}</WithHint>
      </template>
      <n-input-group
        class="input-column"
        :class="{ 'title-beside': input.title_beside }"
      >
        <n-h6 v-if="input.title && !$slots[input.type]" class="input-title">
          {{ input.title }}
        </n-h6>
        <n-input
          v-if="input.type === 'text'"
          v-model:value="input.value.value"
          :clearable="!input.required"
          :maxlength="input.max_length"
          :show-count="!!input.max_length"
          placeholder=""
          v-bind="input.extra"
        />

        <HtmlEditor
          v-if="input.type === 'html'"
          v-model:value="input.value.value"
          v-bind="input.extra"
        />

        <n-input-number
          v-if="input.type === 'number'"
          v-model:value="input.value.value"
          :clearable="!input.required"
          placeholder=""
          style="width: 100%"
          v-bind="input.extra"
        />

        <n-select
          v-if="input.type === 'select'"
          v-model:value="input.value.value"
          :clearable="!input.required"
          :options="toValueLabel(input.shown_options)"
          placeholder=""
          filterable
          show-on-focus
          v-bind="input.extra"
        />

        <n-cascader
          v-if="input.type === 'cascader'"
          v-model:value="input.value.value"
          :clearable="!input.required"
          :filter="cascaderFilter"
          :options="toValue(input.shown_options)"
          placeholder=""
          check-strategy="child"
          expand-trigger="hover"
          filterable
          show-path
          v-bind="input.extra"
        />

        <n-date-picker
          v-if="['date', 'datetime'].includes(input.type)"
          v-model:formatted-value="input.value.value"
          :clearable="!input.required"
          placeholder=""
          :type="input.type"
          v-bind="input.extra"
        />

        <n-dynamic-tags
          v-if="input.type === 'tags'"
          v-model:value="input.value.value"
          v-bind="input.extra"
        />

        <n-upload
          v-if="input.type === 'image'"
          list-type="image-card"
          v-model:file-list="input.file_list.value"
          v-bind="input.extra"
          :max="1"
          :show-preview-button="false"
          >{{ _.edit_recipe.add }}
        </n-upload>

        <n-upload
          v-if="input.type === 'images'"
          list-type="image-card"
          v-model:file-list="input.file_list.value"
          v-bind="input.extra"
          accept="image/*"
          multiple
          :show-preview-button="false"
          >{{ _.edit_recipe.add }}
        </n-upload>

        <n-checkbox
          v-if="input.type === 'checkbox'"
          v-model:checked="input.value.value"
        >
          {{ _[group][input.key] }}
        </n-checkbox>

        <n-dynamic-input
          v-if="input.type === 'dynamic-input-select'"
          v-model:value="input.value.value"
          placeholder=""
          show-sort-button
          v-bind="input.extra"
          :on-create="() => ({ key: toValueLabel(input.shown_options)[0].key })"
        >
          <template #create-button-default>Add</template>
          <template #default="{ value }">
            <n-select
              v-model:value="value.key"
              :options="toValueLabel(input.shown_options)"
              filterable
              :clearable="false"
              placeholder=""
              show-on-focus
              @update:value="input.value.value = input.value.value"
            ></n-select>
          </template>
        </n-dynamic-input>

        <n-flex
          v-if="input.type === 'checkboxes'"
          :vertical="input.vertical"
          style="width: 100%"
          v-bind="input.extra"
        >
          <component
            v-for="item in input.checkboxes"
            :is="NCheckbox"
            :key="item.key"
            v-model:checked="item.value.value"
          >
            <WithHint :hint="toValue(item.hint)">{{ toValue(item.label) }}</WithHint>
          </component>
        </n-flex>

        <slot :name="input.type" :input="input" />

        <n-button-group v-if="input.action">
          <n-button
            v-if="input.action"
            @click="input.action.onClick"
            v-bind="input.action.extra"
            >{{ toValue(input.action.label) }}
          </n-button>
        </n-button-group>
      </n-input-group>
    </n-form-item-gi>
  </n-grid>
</template>

<style scoped>
.input-column {
  flex-direction: column;
  align-items: end;
  justify-content: end;
}

.input-title {
  width: 100%;
  margin-bottom: 6px;
}

@media (min-width: 640px) {
  .title-beside {
    flex-direction: row;
    align-items: baseline;
    justify-content: start;
  }

  .title-beside .input-title {
    flex: none;
    width: 9rem;
    margin: 0;
    padding-left: 12px;
  }
}
</style>
