<script setup>
import { NButton, NForm, NH2, NSpin, NUpload, useMessage } from "naive-ui"
import { faCheck } from "@fortawesome/free-solid-svg-icons"
import { AxiosError } from "axios"
import { storeToRefs } from "pinia"
import { computed, ref, watch } from "vue"
import { useRouter } from "vue-router"
import FileLinks from "@/apps/gamebook/components/FileLinks.vue"
import {
  CATEGORY_FIELDS,
  MULTIPLE_CATEGORY_FIELDS,
  categoryOptions,
  noteOf,
} from "@/apps/gamebook/data/categories.js"
import { gamesApi, useGamebookOptionsStore } from "@/apps/gamebook/data/games.js"
import AppPage from "@/common/components/AppPage.vue"
import GenericForm from "@/common/components/GenericForm.vue"
import { scrollToFirstFormError } from "@/common/composables/helpers.js"
import { icon } from "@/common/composables/render.js"
import { handleAxiosError } from "@/common/composables/setup.js"
import { _ } from "@/common/composables/translations.js"
import { useAuthStore } from "@/common/data/auth.js"

const props = defineProps({ id: Number })

const router = useRouter()
const message = useMessage()
const { isGamebookEditor } = storeToRefs(useAuthStore())
const optionsStore = useGamebookOptionsStore()
const { categories, administrationUnits } = storeToRefs(optionsStore)
optionsStore.load().catch(handleAxiosError(_.value.gamebook.load_error))

const NEW_GAME = { is_original: true, is_public: false, tags: [] }

const game = ref(null)
watch(
  () => props.id,
  async id => {
    game.value = null
    try {
      game.value = id ? await gamesApi.get(id) : { ...NEW_GAME }
    } catch (error) {
      handleAxiosError(_.value.gamebook.load_error)(error)
    }
  },
  { immediate: true },
)

const field = (key, extra = {}) => ({
  key,
  hint: _.value.Game[`${key}_hint`],
  span: 2,
  ...extra,
})
const textArea = { type: "textarea", autosize: { minRows: 2 } }

const basicInputs = computed(() => [
  field("name", { type: "text", required: true, max_length: 60 }),
  field("short_description", {
    type: "text",
    required: true,
    max_length: 250,
    extra: textArea,
  }),
  ...(isGamebookEditor.value
    ? [
        field("contributor_email", {
          type: "text",
          label: _.value.gamebook.contributor_email,
          hint: _.value.gamebook.contributor_email_hint,
        }),
      ]
    : []),
  field("administration_unit", {
    type: "select",
    options: administrationUnits.value.map(unit => ({
      value: unit.id,
      label: unit.name,
    })),
  }),
  field("is_original", { type: "checkbox", hide_label: true }),
  field("origin", {
    type: "text",
    required: true,
    only_if: data => !data.is_original,
    extra: textArea,
  }),
  field("is_public", { type: "checkbox", hide_label: true }),
])

const categoryInputs = computed(() => [
  field("tags", {
    type: "select",
    options: categoryOptions(categories.value.tags),
    extra: { multiple: true },
  }),
  // a rule rather than `required`, which would preselect the first category
  ...CATEGORY_FIELDS.flatMap(category => [
    field(category, {
      type: "select",
      span: 1,
      options: categoryOptions(categories.value[category]),
      extra: { multiple: MULTIPLE_CATEGORY_FIELDS.has(category) },
      rules: [
        {
          required: true,
          type: MULTIPLE_CATEGORY_FIELDS.has(category) ? "array" : "string",
          trigger: "change",
          message: _.value.common.required,
        },
      ],
    }),
    field(noteOf(category), { type: "text", span: 1, extra: textArea }),
  ]),
])

const descriptionInputs = computed(() =>
  ["goal", "motivation", "description", "material", "notes"].map(key =>
    field(key, {
      type: "html",
      required: key === "description",
      extra: { rich: true },
    }),
  ),
)

const sections = computed(() => [
  { title: _.value.gamebook.section_basics, inputs: basicInputs.value },
  { title: _.value.gamebook.section_categories, inputs: categoryInputs.value },
  { title: _.value.gamebook.section_description, inputs: descriptionInputs.value },
])

const newFiles = ref([])
const form = ref()
const saving = ref(false)
const backendErrors = ref({})

const EDITABLE = new Set([
  "contributor_email",
  ...sections.value.flatMap(section => section.inputs.map(input => input.key)),
  ...CATEGORY_FIELDS.map(noteOf),
])

const payload = () =>
  Object.fromEntries(
    Object.entries(game.value).filter(
      ([key, value]) => EDITABLE.has(key) && value !== undefined,
    ),
  )

const removeFile = async file => {
  try {
    await gamesApi.removeFile(file.id)
    game.value.files = game.value.files.filter(row => row.id !== file.id)
  } catch (error) {
    handleAxiosError(_.value.gamebook.action_error)(error)
  }
}

const uploadFiles = async id => {
  for (const file of newFiles.value) {
    try {
      await gamesApi.addFile(id, file.file)
    } catch (error) {
      handleAxiosError(_.value.gamebook.file_error)(error)
    }
  }
}

const save = async () => {
  try {
    await form.value.validate()
  } catch {
    scrollToFirstFormError()
    return
  }
  saving.value = true
  backendErrors.value = {}
  try {
    const saved = props.id
      ? await gamesApi.update(props.id, payload())
      : await gamesApi.create(payload())
    await uploadFiles(saved.id)
    message.success(_.value.gamebook.saved)
    router.push({ name: "gamebook-game", params: { id: saved.id } })
  } catch (error) {
    if (error instanceof AxiosError && error.response?.status === 400)
      backendErrors.value = error.response.data
    else handleAxiosError(_.value.gamebook.save_error)(error)
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <n-spin v-if="!game" style="min-height: 10rem" />
  <AppPage v-else :title="id ? _.gamebook.edit_title : _.gamebook.create_title">
    <template #actions>
      <n-button
        type="primary"
        :loading="saving"
        :render-icon="icon(faCheck)"
        @click="save"
        >{{ _.common.save }}</n-button
      >
    </template>
    <n-form ref="form" :model="game" class="form">
      <section v-for="section in sections" :key="section.title" class="panel">
        <n-h2>{{ section.title }}</n-h2>
        <GenericForm
          v-model:data="game"
          :inputs="section.inputs"
          :backend-errors="backendErrors"
          group="Game"
        />
      </section>
      <section class="panel">
        <n-h2>{{ _.gamebook.files }}</n-h2>
        <FileLinks
          v-if="game.files?.length"
          :files="game.files"
          removable
          @remove="removeFile"
        />
        <n-upload v-model:file-list="newFiles" :default-upload="false" multiple>
          <n-button>{{ _.gamebook.add_files }}</n-button>
        </n-upload>
      </section>
    </n-form>
  </AppPage>
</template>

<style scoped>
.form {
  display: flex;
  flex-direction: column;
  gap: 22px;
}
</style>
