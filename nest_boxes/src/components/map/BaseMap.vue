<script setup>
import {
  computed,
  onBeforeUnmount,
  onMounted,
  provide,
  reactive,
  ref,
  shallowRef,
  watch,
} from "vue"
import { Map as MaplibreMap, NavigationControl } from "maplibre-gl"
import { useMessage } from "naive-ui"

import { recallCamera, rememberCamera } from "@/components/map/camera.js"
import { LocateControl } from "@/components/map/LocateControl.js"
import PositionMarker from "@/components/map/PositionMarker.vue"
import { styleFor } from "@/components/map/mapStyle.js"
import { terrainSources } from "@/components/map/terrain.js"
import "@/components/map/maplibre.js"
import { loadBaseStyle } from "@/components/map/baseStyle.js"
import { CZECHIA_BOUNDS, MAP_ATTRIBUTION } from "@/config.js"
import { palette } from "@/composables/theme.js"
import { usePosition } from "@/composables/usePosition.js"

const props = defineProps({
  bounds: { type: Array, default: () => CZECHIA_BOUNDS },
  interactive: { type: Boolean, default: true },
  // the part of the map hidden under a bottom sheet, kept out of fitBounds
  bottomInset: { type: Number, default: 0 },
  // names the view to come back to: the map opens where it was left, not at `bounds`
  rememberAs: { type: String, default: null },
})

const emit = defineEmits(["ready"])
const message = useMessage()
const { position, tracking, start: startTracking, stop: stopTracking } = usePosition()

const container = ref(null)
const map = shallowRef(null)
const baseStyle = shallowRef(null)
const overlays = reactive(new Map())

// Overlays are part of the style, so a theme switch (setStyle) keeps them
// and recolours them along with the base layers.
const style = computed(() => {
  if (!baseStyle.value) return null
  const full = styleFor(baseStyle.value, palette.value, terrainSources())
  for (const build of overlays.values()) {
    const overlay = build(palette.value)
    full.sources = { ...full.sources, ...overlay.sources }
    full.layers = [...full.layers, ...overlay.layers]
  }
  return full
})

provide("map", {
  map,
  setOverlay: (id, build) => overlays.set(id, build),
  removeOverlay: id => overlays.delete(id),
})

let resizeObserver = null
let stopStyleWatch = null
let stopInsetWatch = null
let stopTrackingWatch = null

// Turned on by the button, the map flies to the first fix; turned on by a
// page (a batch link), it stays on the boxes
let centerOnFix = false

const toggleTracking = () => {
  if (tracking.value) return stopTracking()
  centerOnFix = true
  startTracking({
    onDenied: () =>
      message.error("Prohlížeč polohu telefonu nepovolil. Povol ji v nastavení webu."),
  })
}

watch(position, value => {
  if (!value || !centerOnFix || !map.value) return
  centerOnFix = false
  map.value.easeTo({
    center: value.coordinates,
    zoom: Math.max(map.value.getZoom(), 16),
  })
})

onMounted(async () => {
  baseStyle.value = await loadBaseStyle()
  const remembered = props.rememberAs && recallCamera(props.rememberAs)
  map.value = new MaplibreMap({
    container: container.value,
    style: style.value,
    ...(remembered || {
      bounds: props.bounds,
      fitBoundsOptions: {
        padding: { top: 24, left: 24, right: 24, bottom: 24 + props.bottomInset },
      },
    }),
    interactive: props.interactive,
    attributionControl: { customAttribution: MAP_ATTRIBUTION },
    dragRotate: false,
    // Shift + click picks boxes, see AreasMapView
    boxZoom: false,
    pitchWithRotate: false,
  })
  map.value.touchZoomRotate.disableRotation()
  if (remembered) map.value.jumpTo({ padding: { bottom: props.bottomInset } })
  if (props.rememberAs)
    map.value.on("moveend", () => rememberCamera(props.rememberAs, map.value))
  if (props.interactive) {
    map.value.addControl(new NavigationControl({ showCompass: false }))
    const locateControl = new LocateControl(toggleTracking)
    map.value.addControl(locateControl)
    stopTrackingWatch = watch(tracking, active => locateControl.setActive(active), {
      immediate: true,
    })
  }
  resizeObserver = new ResizeObserver(() => map.value.resize())
  resizeObserver.observe(container.value)
  // Camera moves work before "load", which waits for slow tiles too
  emit("ready", map.value)
  stopStyleWatch = watch(style, value => map.value.setStyle(value))
  // The sheet covers more or less of the map, which itself stays put: the
  // centre moves to the point that is in the middle of the uncovered part
  stopInsetWatch = watch(
    () => props.bottomInset,
    inset => {
      const { top } = map.value.getPadding()
      const { clientWidth: width, clientHeight: height } = container.value
      map.value.jumpTo({
        center: map.value.unproject([width / 2, top + (height - top - inset) / 2]),
        padding: { bottom: inset },
      })
    },
  )
})

onBeforeUnmount(() => {
  stopStyleWatch?.()
  stopInsetWatch?.()
  stopTrackingWatch?.()
  resizeObserver?.disconnect()
  map.value?.remove()
})
</script>

<template>
  <div ref="container" class="map" data-testid="map">
    <template v-if="map">
      <slot />
      <PositionMarker v-if="interactive" :position="position" />
    </template>
  </div>
</template>

<style scoped>
.map {
  position: relative;
  width: 100%;
  height: 100%;
  min-height: 0;
  background: var(--map-out);
}
</style>
