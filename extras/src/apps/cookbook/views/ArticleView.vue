<script setup>
import { NButton } from "naive-ui"
import { faPen } from "@fortawesome/free-solid-svg-icons"
import { storeToRefs } from "pinia"
import { ref, watch } from "vue"
import AppPage from "@/common/components/AppPage.vue"
import HtmlText from "@/common/components/HtmlText.vue"
import HtmlEditor from "@shared/components/HtmlEditor.vue"
import { useRender } from "@/common/composables/render.js"
import { handleAxiosError } from "@/common/composables/setup.js"
import { _ } from "@/common/composables/translations.js"
import { useAuthStore } from "@/common/data/auth.js"
import {
  getArticle,
  saveArticle,
  uploadArticleImage,
} from "@/apps/cookbook/data/articles.js"

const props = defineProps({ slug: { type: String, required: true } })

const { icon } = useRender()
const { isEditor } = storeToRefs(useAuthStore())

const article = ref(null)
const draft = ref(null)

// Every article route renders this view, so moving between articles
// reuses the instance.
watch(
  () => props.slug,
  async slug => {
    article.value = null
    draft.value = null
    article.value = await getArticle(slug)
  },
  { immediate: true },
)

const uploadImage = async image => {
  try {
    return await uploadArticleImage(props.slug, image)
  } catch (e) {
    handleAxiosError(_.value.article.image_error)(e)
    return null
  }
}

const save = async () => {
  try {
    article.value = await saveArticle({ slug: props.slug, content: draft.value })
    draft.value = null
  } catch (e) {
    handleAxiosError(_.value.common.save_error)(e)
  }
}
</script>

<template>
  <AppPage :title="_.menu[slug]" class="article-page">
    <template v-if="isEditor && article" #actions>
      <template v-if="draft !== null">
        <n-button type="primary" @click="save">{{ _.common.save }}</n-button>
        <n-button @click="draft = null">{{ _.common.clear }}</n-button>
      </template>
      <n-button v-else :render-icon="icon(faPen)" @click="draft = article.content">{{
        _.article.edit
      }}</n-button>
    </template>
    <template v-if="article">
      <HtmlEditor
        v-if="draft !== null"
        v-model:value="draft"
        rich
        :upload-image="uploadImage"
      />
      <HtmlText v-else-if="article.content" :html="article.content" />
      <p v-else class="muted">{{ _.article.empty }}</p>
    </template>
  </AppPage>
</template>

<style scoped>
.article-page {
  width: 100%;
  max-width: 760px;
  margin: 0 auto;
}
</style>
