import { createApi } from "@/common/data/client.js"

export const { client, fetchAll, upsert, crudApi } = createApi("/api/cookbook")
