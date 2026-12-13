import { defineStore } from "pinia"
import { computed, ref } from "vue"
import { accountApi } from "@/common/data/client.js"
import { handleAxiosError } from "@/common/composables/setup.js"

export const authApi = {
  whoami: () => accountApi.client.get("/auth/whoami/").then(r => r.data),
  checkEmail: (email, config) =>
    accountApi.client.post("/auth/check_email/", { email }, config).then(r => r.data),
  validatePassword: password =>
    accountApi.client.post("/auth/validate_password/", { password }).then(r => r.data),
  login: payload => accountApi.client.post("/auth/login/", payload).then(r => r.data),
  register: payload =>
    accountApi.client.post("/auth/register/", payload).then(r => r.data),
}

/**
 * Default shape of the auth state. Mirrors the response of GET /auth/whoami/
 * (see backend `api/cookbook/views/auth.py#get_user_data`). Anonymous users
 * get this exact object; authenticated users additionally have `user.token`
 * and (for chefs) the full ChefSerializer payload under `chef`.
 *
 * @typedef {Object} AuthState
 * @property {boolean} is_authenticated
 * @property {boolean} is_chef
 * @property {boolean} is_editor
 * @property {boolean} is_gamebook_editor
 * @property {{ first_name?: string, last_name?: string, email?: string, token?: string }} user
 * @property {{ user_id?: number, name?: string, email?: string, photo?: object, is_editor?: boolean }} chef
 */
export const AUTH_SHAPE = Object.freeze({
  is_authenticated: false,
  is_chef: false,
  is_editor: false,
  is_gamebook_editor: false,
  user: {},
  chef: {},
})

const blankAuth = () => ({ ...AUTH_SHAPE, user: {}, chef: {} })

export const useAuthStore = defineStore(
  "auth",
  () => {
    const me = ref(blankAuth())

    const token = computed(() => me.value.user?.token ?? null)
    const isAuthenticated = computed(() => !!me.value.is_authenticated)
    const isChef = computed(() => !!me.value.is_chef)
    const isEditor = computed(() => !!me.value.is_editor)
    const isGamebookEditor = computed(() => !!me.value.is_gamebook_editor)
    const chefId = computed(() => me.value.chef?.id ?? null)

    const setMe = data => {
      me.value = { ...blankAuth(), ...data }
    }

    const whoami = async () => {
      try {
        setMe(await authApi.whoami())
      } catch (e) {
        handleAxiosError("Failed to fetch auth whoami")(e)
      }
    }

    const logout = () => {
      me.value = blankAuth()
    }

    return {
      me,
      token,
      isAuthenticated,
      isChef,
      isEditor,
      isGamebookEditor,
      chefId,
      setMe,
      whoami,
      logout,
    }
  },
  // Versioned key so a shape change here (or the move from the old
  // useStorage("auth", ...) ref) doesn't try to hydrate stale data.
  { persist: { key: "cookbook:auth:v1" } },
)

/**
 * Token getter for non-component code (e.g. axios interceptors). Returns
 * the token string, or null when no user is logged in. Pinia auto-unwraps
 * the underlying computed on store access, so this is a plain value.
 */
export const getAuthToken = () => useAuthStore().token
