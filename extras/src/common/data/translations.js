import { accountApi } from "@/common/data/client.js"

export const translationsApi = {
  fetch: () => accountApi.client.get("/extras/translations/").then(r => r.data),
}
