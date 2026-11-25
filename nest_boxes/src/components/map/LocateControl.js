import { icons } from "@/assets/icons.js"

/** The map's button that turns showing the phone's position on and off. */
export class LocateControl {
  constructor(onClick) {
    this.container = document.createElement("div")
    this.container.className = "maplibregl-ctrl maplibregl-ctrl-group"
    this.button = document.createElement("button")
    this.button.type = "button"
    this.button.className = "locate-button"
    this.button.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${icons.locate}</svg>`
    this.button.addEventListener("click", onClick)
    this.container.append(this.button)
    this.setActive(false)
  }

  onAdd() {
    return this.container
  }

  onRemove() {
    this.container.remove()
  }

  setActive(active) {
    const label = active ? "Skrýt moji polohu" : "Ukázat moji polohu"
    this.button.classList.toggle("active", active)
    this.button.setAttribute("aria-pressed", String(active))
    this.button.setAttribute("aria-label", label)
    this.button.title = label
  }
}
