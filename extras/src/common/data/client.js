import axios from "axios"
import axiosRetry, { exponentialDelay, isNetworkError } from "axios-retry"
import { ConcurrencyManager } from "@/common/composables/concurrencyManager.js"
import { getAuthToken } from "@/common/data/auth.js"

// Cap simultaneous in-flight requests so a fan-out from one view (e.g.
// EditRecipeView preloading chefs/difficulties/tags/units/ingredients in
// parallel) doesn't overwhelm a single shared dev backend. Tune up if it
// becomes a bottleneck.
const MAX_CONCURRENT_REQUESTS = 5

// Global retry for transient failures. Photo uploads on slow networks were
// the trigger, but every call site benefits — flaky cellular connections
// drop network errors and 5xx alike. POST stays *not* retried because
// re-sending a creation request after the response is lost can duplicate
// the resource; PATCH/PUT/DELETE/GET/HEAD/OPTIONS are safe.
const RETRYABLE_METHODS = new Set(["get", "head", "options", "put", "patch", "delete"])

/**
 * An axios client for one app's API (`/api/cookbook`, `/api/gamebook`, …),
 * with the helpers bound to it.
 */
export const createApi = baseURL => {
  const client = axios.create({ baseURL })
  ConcurrencyManager(client, MAX_CONCURRENT_REQUESTS)

  axiosRetry(client, {
    retries: 3,
    retryDelay: exponentialDelay,
    retryCondition: error => {
      const method = (error.config?.method || "").toLowerCase()
      if (!RETRYABLE_METHODS.has(method)) return false
      if (isNetworkError(error)) return true
      if (error.code === "ECONNABORTED") return true
      const status = error.response?.status
      return typeof status === "number" && status >= 500 && status <= 599
    },
  })

  client.interceptors.request.use(config => {
    const token = getAuthToken()
    if (token) config.headers["Authorization"] = `Token ${token}`
    return config
  })

  /**
   * Walk a paginated DRF list endpoint, returning all results.
   *
   * DRF returns absolute `next` URLs built from the request's Host header,
   * which can point to a different origin/port than the SPA (matters under
   * the e2e stack, which runs on a non-default port while the dev stack
   * might also be up). Strip scheme+host AND the axios baseURL prefix
   * so axios re-prepends the right one.
   */
  const toRelative = url => {
    const noOrigin = url.replace(/^https?:\/\/[^/]+/, "")
    return baseURL && noOrigin.startsWith(baseURL)
      ? noOrigin.slice(baseURL.length)
      : noOrigin
  }
  const fetchAll = async url => {
    const out = []
    let next = url
    while (next) {
      const { data } = await client.get(toRelative(next))
      if (!Array.isArray(data.results)) return [data]
      out.push(...data.results)
      next = data.next
    }
    return out
  }

  /**
   * Unwrap {base64data} blobs the file-input component nests around new
   * uploads. Existing thumbnail dicts (read-only) pass through unchanged —
   * DRF's ImageField ignores them on PATCH.
   */
  const stripFileWrappers = payload => {
    const out = {}
    for (const [k, v] of Object.entries(payload)) {
      out[k] = v && typeof v === "object" && "base64data" in v ? v.base64data : v
    }
    return out
  }

  const upsert = async (basePath, payload) => {
    const id = payload.id
    const url = `${basePath}/${id ? `${id}/` : ""}`
    const method = id ? "patch" : "post"
    const { data } = await client[method](url, stripFileWrappers(payload))
    return data
  }

  /**
   * Build a default `{ list, get, save }` namespace for an entity that lives
   * at `${path}/`. Saves PATCH for existing rows, POST for new ones.
   */
  const crudApi = path => ({
    list: () => fetchAll(`${path}/`),
    get: id => client.get(`${path}/${id}/`).then(r => r.data),
    save: payload => upsert(path, payload),
    remove: id => client.delete(`${path}/${id}/`),
  })

  return { client, fetchAll, upsert, crudApi }
}

// Sign-in, registration and translations are served by the cookbook API for
// every app in extras.
export const accountApi = createApi("/api/cookbook")
