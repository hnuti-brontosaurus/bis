<script setup>
import { NButton, NCheckbox, NFlex, NInput, NTag, NUpload, useDialog } from "naive-ui"
import { faTrash } from "@fortawesome/free-solid-svg-icons"
import { storeToRefs } from "pinia"
import { ref, watch } from "vue"
import { useRoute } from "vue-router"
import FileLinks from "@/apps/gamebook/components/FileLinks.vue"
import { gamesApi } from "@/apps/gamebook/data/games.js"
import { icon } from "@/common/composables/render.js"
import { handleAxiosError } from "@/common/composables/setup.js"
import { _ } from "@/common/composables/translations.js"
import { useAuthStore } from "@/common/data/auth.js"

const props = defineProps({ gameId: Number })

const route = useRoute()
const dialog = useDialog()
const { isAuthenticated } = storeToRefs(useAuthStore())

const comments = ref([])
const draft = ref({ comment: "", is_public: true, files: [] })
const sending = ref(false)

const load = async () => {
  try {
    comments.value = await gamesApi.comments(props.gameId)
  } catch (error) {
    handleAxiosError(_.value.gamebook.load_error)(error)
  }
}
watch(() => props.gameId, load, { immediate: true })

const send = async () => {
  sending.value = true
  try {
    const comment = await gamesApi.addComment({
      game: props.gameId,
      comment: draft.value.comment,
      is_public: draft.value.is_public,
      new_files: draft.value.files.map(file => file.file),
    })
    comments.value.push(comment)
    draft.value = { comment: "", is_public: true, files: [] }
  } catch (error) {
    handleAxiosError(_.value.gamebook.save_error)(error)
  } finally {
    sending.value = false
  }
}

const remove = comment =>
  dialog.warning({
    title: _.value.gamebook.comment_delete_confirm,
    positiveText: _.value.gamebook.delete,
    negativeText: _.value.common.back,
    onPositiveClick: async () => {
      try {
        await gamesApi.removeComment(comment.id)
        comments.value = comments.value.filter(row => row.id !== comment.id)
      } catch (error) {
        handleAxiosError(_.value.gamebook.action_error)(error)
      }
    },
  })

const dateOf = comment => new Date(comment.created_at).toLocaleDateString("cs")
</script>

<template>
  <n-flex vertical :size="16">
    <article v-for="comment in comments" :key="comment.id" class="comment">
      <n-flex align="center" :size="8">
        <b>{{ comment.author.name }}</b>
        <span class="muted small">{{ dateOf(comment) }}</span>
        <n-tag v-if="!comment.is_public" size="small">{{ _.gamebook.private }}</n-tag>
        <n-button
          v-if="comment.can_delete"
          text
          size="small"
          :render-icon="icon(faTrash)"
          :title="_.gamebook.comment_delete"
          :aria-label="_.gamebook.comment_delete"
          @click="remove(comment)"
        />
      </n-flex>
      <p class="comment-text">{{ comment.comment }}</p>
      <FileLinks v-if="comment.files.length" :files="comment.files" />
    </article>

    <n-flex v-if="isAuthenticated" vertical :size="10">
      <n-input
        v-model:value="draft.comment"
        type="textarea"
        :placeholder="_.gamebook.comment_placeholder"
        :autosize="{ minRows: 3 }"
      />
      <n-upload v-model:file-list="draft.files" :default-upload="false" multiple>
        <n-button size="small">{{ _.gamebook.comment_files }}</n-button>
      </n-upload>
      <n-flex justify="space-between" align="center">
        <n-checkbox
          :checked="!draft.is_public"
          @update:checked="value => (draft.is_public = !value)"
          >{{ _.gamebook.comment_private }}</n-checkbox
        >
        <n-button
          type="primary"
          :disabled="!draft.comment.trim()"
          :loading="sending"
          @click="send"
          >{{ _.gamebook.comment_submit }}</n-button
        >
      </n-flex>
    </n-flex>
    <router-link
      v-else
      :to="{ name: 'gamebook-login', query: { next: route.fullPath } }"
      >{{ _.gamebook.sign_in_to_comment }}</router-link
    >
  </n-flex>
</template>

<style scoped>
.comment {
  padding-bottom: 12px;
  border-bottom: 1px solid var(--line);
}

.comment-text {
  margin: 6px 0;
  white-space: pre-line;
}
</style>
