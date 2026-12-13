import "@/common/assets/main.css"

import { createApp } from "vue"

import App from "@/AppProviders.vue"
import router from "@/router.js"
import { pinia } from "@/common/data/pinia.js"
import { initSentry } from "@/sentry.js"

const app = createApp(App)
initSentry(app)

app.use(pinia)
app.use(router)

router.isReady().then(() => app.mount("#app"))
