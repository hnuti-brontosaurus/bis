<script setup>
import { EditorContent, useEditor } from "@tiptap/vue-3"
import { BubbleMenu } from "@tiptap/vue-3/menus"
import Image from "@tiptap/extension-image"
import { TableKit } from "@tiptap/extension-table"
import StarterKit from "@tiptap/starter-kit"
import "emoji-picker-element"
import emojiData from "emoji-picker-element-data/en/emojibase/data.json?url"
import { FontAwesomeIcon } from "@fortawesome/vue-fontawesome"
import {
  faBold,
  faFaceSmile,
  faImage,
  faItalic,
  faLink,
  faListOl,
  faListUl,
  faMinus,
  faQuoteLeft,
  faTable,
} from "@fortawesome/free-solid-svg-icons"
import { NButton, NInput, NInputGroup, NPopover } from "naive-ui"
import { ref, watch } from "vue"

// Shared by the extras and the nest boxes, so its text is Czech inline: the
// nest boxes have no translations.
const value = defineModel("value", { type: String, default: "" })
const props = defineProps({
  // Headings, quotes and horizontal rules.
  rich: { type: Boolean, default: false },
  tables: { type: Boolean, default: false },
  // Turns on images: takes a data URI, resolves to the uploaded image's URL,
  // or to null when the upload failed and the caller has reported it.
  uploadImage: { type: Function, default: null },
})

// The backend's sanitizers (`SanitizedHTMLField` and its subclasses in
// api/helpers.py) keep exactly the markup these extensions produce, so the two
// have to change together. Cells can't be merged: the sanitizer drops colspan
// and rowspan. The image size is stored as a class, so the page lays the image
// out the same way at any screen width.
const IMAGE_SIZES = [
  { size: "small-left", label: "Malý vlevo" },
  { size: "small-right", label: "Malý vpravo" },
  { size: "medium", label: "Střední" },
  { size: "full", label: "Celá šířka" },
]

const SizedImage = Image.extend({
  addAttributes() {
    return {
      ...this.parent(),
      size: {
        default: "small-left",
        parseHTML: element =>
          IMAGE_SIZES.find(({ size }) => element.classList.contains(`size-${size}`))
            ?.size,
        renderHTML: ({ size }) => ({ class: `size-${size}` }),
      },
    }
  },
})

const editor = useEditor({
  content: value.value,
  extensions: [
    StarterKit.configure({
      blockquote: props.rich && {},
      code: false,
      codeBlock: false,
      heading: props.rich && { levels: [2, 3] },
      horizontalRule: props.rich && {},
      strike: false,
      underline: false,
      link: {
        openOnClick: false,
        defaultProtocol: "https",
        HTMLAttributes: { target: "_blank", rel: "noopener noreferrer" },
      },
    }),
    ...(props.uploadImage ? [SizedImage] : []),
    ...(props.tables ? [TableKit] : []),
  ],
  onUpdate: ({ editor }) => (value.value = editor.isEmpty ? "" : editor.getHTML()),
})

// Writing the editor's own output back into it would reset the cursor.
watch(value, html => {
  const current = editor.value.isEmpty ? "" : editor.value.getHTML()
  if (html !== current) editor.value.commands.setContent(html)
})

const RICH_FORMATS = [
  {
    name: "heading",
    attributes: { level: 2 },
    label: "H2",
    title: "Nadpis",
    toggle: chain => chain.toggleHeading({ level: 2 }),
  },
  {
    name: "heading",
    attributes: { level: 3 },
    label: "H3",
    title: "Podnadpis",
    toggle: chain => chain.toggleHeading({ level: 3 }),
  },
  {
    name: "blockquote",
    icon: faQuoteLeft,
    title: "Citace",
    toggle: chain => chain.toggleBlockquote(),
  },
  {
    name: "horizontalRule",
    icon: faMinus,
    title: "Oddělovač",
    toggle: chain => chain.setHorizontalRule(),
  },
]

const FORMATS = [
  ...(props.rich ? RICH_FORMATS : []),
  {
    name: "bold",
    icon: faBold,
    title: "Tučně",
    toggle: chain => chain.toggleBold(),
  },
  {
    name: "italic",
    icon: faItalic,
    title: "Kurzíva",
    toggle: chain => chain.toggleItalic(),
  },
  {
    name: "bulletList",
    icon: faListUl,
    title: "Odrážky",
    toggle: chain => chain.toggleBulletList(),
  },
  {
    name: "orderedList",
    icon: faListOl,
    title: "Číslovaný seznam",
    toggle: chain => chain.toggleOrderedList(),
  },
]

const TABLE_ACTIONS = [
  { label: "+ řádek", run: chain => chain.addRowAfter() },
  { label: "+ sloupec", run: chain => chain.addColumnAfter() },
  { label: "− řádek", run: chain => chain.deleteRow() },
  { label: "− sloupec", run: chain => chain.deleteColumn() },
  { label: "Smazat tabulku", run: chain => chain.deleteTable() },
]

const readDataUri = file =>
  new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result)
    reader.onerror = () => reject(reader.error)
    reader.readAsDataURL(file)
  })

const imageInput = ref(null)
const uploadingImage = ref(false)
const insertImage = async event => {
  const [file] = event.target.files
  event.target.value = ""
  uploadingImage.value = true
  try {
    const src = await props.uploadImage(await readDataUri(file))
    if (src) editor.value.chain().focus().setImage({ src }).run()
  } finally {
    uploadingImage.value = false
  }
}

const EMOJI_CATEGORIES = {
  "smileys-emotion": "Smajlíci a emoce",
  "people-body": "Lidé a tělo",
  "animals-nature": "Zvířata a příroda",
  "food-drink": "Jídlo a pití",
  "travel-places": "Cestování a místa",
  activities: "Aktivity",
  objects: "Předměty",
  symbols: "Symboly",
  flags: "Vlajky",
}
const EMOJI_PICKER_TEXTS = {
  categoriesLabel: "Kategorie",
  emojiUnsupportedMessage: "Tvůj prohlížeč neumí zobrazit barevné emoji.",
  favoritesLabel: "Oblíbené",
  loadingMessage: "Načítám…",
  networkErrorMessage: "Emoji se nepodařilo načíst.",
  regionLabel: "Výběr emoji",
  searchDescription:
    "Až se objeví výsledky, vyber šipkami nahoru a dolů a potvrď Enterem.",
  searchLabel: "Hledat (anglicky)",
  searchResultsLabel: "Výsledky hledání",
  skinToneDescription: "Po rozbalení vyber šipkami nahoru a dolů a potvrď Enterem.",
  skinToneLabel: "Vyber odstín pleti (teď {skinTone})",
  skinTonesLabel: "Odstíny pleti",
  skinTones: [
    "Výchozí",
    "Světlý",
    "Středně světlý",
    "Střední",
    "Středně tmavý",
    "Tmavý",
  ],
  categories: EMOJI_CATEGORIES,
}
const showEmojiPicker = ref(false)
const insertEmoji = event => {
  editor.value.chain().focus().insertContent(event.detail.unicode).run()
  showEmojiPicker.value = false
}

const linkUrl = ref("")
const showLinkInput = ref(false)
const openLinkInput = () => {
  linkUrl.value = editor.value.getAttributes("link").href ?? ""
  showLinkInput.value = true
}
const insertLink = () => {
  const chain = editor.value.chain().focus().extendMarkRange("link")
  const url = linkUrl.value.trim()
  // A path stays relative: links within an app are followed in the app.
  const href = /^([a-z]+:|\/)/i.test(url) ? url : `https://${url}`
  if (url) chain.setLink({ href }).run()
  else chain.unsetLink().run()
  showLinkInput.value = false
}
</script>

<template>
  <div v-if="editor" class="html-editor">
    <div class="toolbar">
      <n-button
        v-for="format in FORMATS"
        :key="format.title"
        size="small"
        quaternary
        :type="editor.isActive(format.name, format.attributes) ? 'primary' : 'default'"
        :title="format.title"
        :aria-label="format.title"
        @click="format.toggle(editor.chain().focus()).run()"
      >
        <font-awesome-icon v-if="format.icon" :icon="format.icon" />
        <template v-else>{{ format.label }}</template>
      </n-button>
      <n-popover
        v-model:show="showLinkInput"
        trigger="manual"
        placement="bottom-start"
        @clickoutside="showLinkInput = false"
      >
        <template #trigger>
          <n-button
            size="small"
            quaternary
            :type="editor.isActive('link') ? 'primary' : 'default'"
            title="Odkaz"
            aria-label="Odkaz"
            @click="openLinkInput"
          >
            <font-awesome-icon :icon="faLink" />
          </n-button>
        </template>
        <n-input-group>
          <n-input
            v-model:value="linkUrl"
            size="small"
            placeholder="https://"
            autofocus
            @keydown.enter.prevent="insertLink"
          />
          <n-button size="small" type="primary" @click="insertLink">Vložit</n-button>
        </n-input-group>
      </n-popover>
      <n-popover
        v-model:show="showEmojiPicker"
        trigger="click"
        placement="bottom-start"
        :show-arrow="false"
        raw
      >
        <template #trigger>
          <n-button size="small" quaternary title="Emoji" aria-label="Emoji">
            <font-awesome-icon :icon="faFaceSmile" />
          </n-button>
        </template>
        <!-- No emoji data exists in Czech, so search matches English names. -->
        <emoji-picker
          class="emoji-picker"
          :data-source="emojiData"
          :i18n.prop="EMOJI_PICKER_TEXTS"
          :emoji-version.prop="17"
          @emoji-click="insertEmoji"
        />
      </n-popover>
      <template v-if="uploadImage">
        <n-button
          size="small"
          quaternary
          :loading="uploadingImage"
          title="Obrázek"
          aria-label="Obrázek"
          @click="imageInput.click()"
        >
          <font-awesome-icon :icon="faImage" />
        </n-button>
        <input
          ref="imageInput"
          type="file"
          accept="image/*"
          hidden
          @change="insertImage"
        />
      </template>
      <n-button
        v-if="tables"
        size="small"
        quaternary
        title="Tabulka"
        aria-label="Tabulka"
        @click="
          editor
            .chain()
            .focus()
            .insertTable({ rows: 3, cols: 3, withHeaderRow: true })
            .run()
        "
      >
        <font-awesome-icon :icon="faTable" />
      </n-button>
    </div>
    <BubbleMenu
      v-if="uploadImage"
      :editor="editor"
      plugin-key="imageSize"
      :should-show="({ editor }) => editor.isActive('image')"
    >
      <div class="bubble-menu">
        <n-button
          v-for="option in IMAGE_SIZES"
          :key="option.size"
          size="tiny"
          quaternary
          :type="
            editor.isActive('image', { size: option.size }) ? 'primary' : 'default'
          "
          @click="
            editor
              .chain()
              .focus()
              .updateAttributes('image', { size: option.size })
              .run()
          "
        >
          {{ option.label }}
        </n-button>
      </div>
    </BubbleMenu>
    <BubbleMenu
      v-if="tables"
      :editor="editor"
      plugin-key="table"
      :should-show="({ editor }) => editor.isActive('table')"
    >
      <div class="bubble-menu">
        <n-button
          v-for="action in TABLE_ACTIONS"
          :key="action.label"
          size="tiny"
          quaternary
          @click="action.run(editor.chain().focus()).run()"
        >
          {{ action.label }}
        </n-button>
      </div>
    </BubbleMenu>
    <EditorContent :editor="editor" class="content html-text" />
  </div>
</template>

<style scoped>
/* Each app maps its theme onto the --editor-* variables. */
.html-editor {
  width: 100%;
  overflow: hidden;
  border: 1px solid var(--editor-border);
  border-radius: var(--editor-radius);
  background: var(--surface);
}

.html-editor:focus-within {
  border-color: var(--primary);
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  gap: 2px;
  padding: 2px 4px;
  border-bottom: 1px solid var(--line);
  background: var(--editor-toolbar);
}

.emoji-picker {
  --background: var(--surface);
  --border-color: var(--line);
  --button-active-background: var(--primary-soft);
  --button-hover-background: var(--editor-toolbar);
  --category-font-color: var(--text);
  --emoji-font-family: "Noto Color Emoji";
  --indicator-color: var(--primary);
  --input-border-color: var(--line);
  --input-font-color: var(--text);
  --input-placeholder-color: var(--muted);
  --outline-color: var(--primary);
  border: 1px solid var(--line);
  border-radius: var(--editor-radius);
  box-shadow: 0 2px 8px var(--editor-shadow);
}

.bubble-menu {
  display: flex;
  gap: 2px;
  padding: 2px 4px;
  border: 1px solid var(--line);
  border-radius: var(--editor-radius);
  background: var(--surface);
  box-shadow: 0 2px 8px var(--editor-shadow);
}

.content :deep(.ProseMirror) {
  min-height: var(--editor-min-height);
  padding: var(--editor-padding);
  outline: none;
}

.content :deep(.ProseMirror-selectednode) {
  outline: 2px solid var(--primary);
}

.content :deep(.selectedCell) {
  background: var(--primary-soft);
}
</style>
