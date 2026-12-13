import { crudApi } from "./client.js"
import { defineByIdStore } from "@/common/data/factory.js"

export const chefsApi = crudApi("/chefs")

export const useChefsStore = defineByIdStore("chefs", chefsApi)
