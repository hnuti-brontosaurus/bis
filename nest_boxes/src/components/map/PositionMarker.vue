<script setup>
import { inject, onBeforeUnmount, watch } from "vue"
import { Marker } from "maplibre-gl"

const props = defineProps({
  // GeoJSON point with `accuracy` in metres, or null
  position: { type: Object, default: null },
})

// At zoom 0 the 512 px wide world spans the equator
const EQUATOR_METRES_PER_PIXEL = 40_075_016.686 / 512

const { map } = inject("map")
const element = document.createElement("div")
element.className = "position-marker"
const accuracy = document.createElement("div")
accuracy.className = "accuracy"
const dot = document.createElement("div")
dot.className = "dot"
element.append(accuracy, dot)
const marker = new Marker({ element, anchor: "center" })

const sizeAccuracy = () => {
  if (!props.position) return
  const [, latitude] = props.position.coordinates
  const metresPerPixel =
    (EQUATOR_METRES_PER_PIXEL * Math.cos((latitude * Math.PI) / 180)) /
    2 ** map.value.getZoom()
  const diameter = `${(2 * props.position.accuracy) / metresPerPixel}px`
  accuracy.style.width = diameter
  accuracy.style.height = diameter
}

watch(
  () => props.position,
  position => {
    if (!position) return marker.remove()
    marker.setLngLat(position.coordinates).addTo(map.value)
    sizeAccuracy()
  },
  { immediate: true },
)

map.value.on("zoom", sizeAccuracy)

onBeforeUnmount(() => {
  map.value.off("zoom", sizeAccuracy)
  marker.remove()
})
</script>

<template>
  <span hidden />
</template>
