import { defineStore } from "pinia"
import { ref } from "vue"
import { client } from "@/apps/gamebook/data/client.js"

const formData = fields => {
  const form = new FormData()
  Object.entries(fields).forEach(([name, value]) =>
    [value].flat().forEach(item => form.append(name, item)),
  )
  return form
}

export const gamesApi = {
  list: params => client.get("/games/", { params }).then(r => r.data),
  get: id => client.get(`/games/${id}/`).then(r => r.data),
  create: game => client.post("/games/", game).then(r => r.data),
  update: (id, changes) => client.patch(`/games/${id}/`, changes).then(r => r.data),
  remove: id => client.delete(`/games/${id}/`),
  setFavourite: (id, on) =>
    client[on ? "put" : "delete"](`/games/${id}/favourites/`).then(r => r.data),
  addFile: (game, file) =>
    client.post("/game_files/", formData({ game, file })).then(r => r.data),
  removeFile: id => client.delete(`/game_files/${id}/`),
  comments: game => client.get("/comments/", { params: { game } }).then(r => r.data),
  addComment: comment => client.post("/comments/", formData(comment)).then(r => r.data),
  removeComment: id => client.delete(`/comments/${id}/`),
}

// What the filters and the edit form choose from, loaded once per visit.
export const useGamebookOptionsStore = defineStore("gamebookOptions", () => {
  const categories = ref({})
  const administrationUnits = ref([])
  const contributors = ref([])
  let loading

  const load = () =>
    (loading ??= Promise.all([
      client.get("/categories/"),
      client.get("/administration_units/"),
      client.get("/contributors/"),
    ]).then(([categoriesResponse, unitsResponse, contributorsResponse]) => {
      categories.value = categoriesResponse.data
      administrationUnits.value = unitsResponse.data
      contributors.value = contributorsResponse.data
    }))

  return { categories, administrationUnits, contributors, load }
})
