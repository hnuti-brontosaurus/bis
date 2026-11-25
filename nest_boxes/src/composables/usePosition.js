import { computed, ref, watch } from "vue"
import { createGlobalState, useGeolocation } from "@vueuse/core"

// One watch for the whole app: turned on, it stays on from page to page until
// the map's locate button turns it off.
export const usePosition = createGlobalState(() => {
  const { coords, locatedAt, error, resume, pause } = useGeolocation({
    immediate: false,
  })
  const tracking = ref(false)
  let onDenied = null

  /** The phone's position as a GeoJSON point with `accuracy` in metres, null until known. */
  const position = computed(() =>
    tracking.value && locatedAt.value !== null
      ? {
          type: "Point",
          coordinates: [coords.value.longitude, coords.value.latitude],
          accuracy: coords.value.accuracy,
        }
      : null,
  )

  const start = options => {
    if (tracking.value) return
    onDenied = options?.onDenied
    tracking.value = true
    resume()
  }

  const stop = () => {
    if (!tracking.value) return
    pause()
    tracking.value = false
    locatedAt.value = null
  }

  // A timeout or no fix yet is retried by the watch itself
  watch(error, value => {
    if (value?.code !== value?.PERMISSION_DENIED) return
    stop()
    onDenied?.()
  })

  return { position, tracking, start, stop }
})
