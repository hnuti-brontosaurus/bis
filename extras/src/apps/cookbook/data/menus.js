import { crudApi } from "./client.js"
import { defineByIdStore } from "@/common/data/factory.js"

export const menusApi = crudApi("/menus")

export const useMenusStore = defineByIdStore("menus", menusApi)
