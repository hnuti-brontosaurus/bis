import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { usePosition } from "@/composables/usePosition.js"

const PERMISSION_DENIED = 1
let report = null
let fail = null
const geolocation = {
  watchPosition: vi.fn((success, error) => {
    report = success
    fail = error
    return 7
  }),
  clearWatch: vi.fn(),
}
// useGeolocation reads the navigator it found when VueUse was imported
Object.defineProperty(window.navigator, "geolocation", { value: geolocation })

const { position, tracking, start, stop } = usePosition()

beforeEach(() => vi.clearAllMocks())
afterEach(stop)

const fix = () =>
  report({ timestamp: 1, coords: { longitude: 17, latitude: 49, accuracy: 6 } })

describe("usePosition", () => {
  it("shares one watch and reports the fix as a point", () => {
    start()
    usePosition().start()
    expect(geolocation.watchPosition).toHaveBeenCalledTimes(1)
    fix()
    expect(position.value).toEqual({
      type: "Point",
      coordinates: [17, 49],
      accuracy: 6,
    })
  })

  it("forgets the position when turned off", () => {
    start()
    fix()
    stop()
    expect(geolocation.clearWatch).toHaveBeenCalledWith(7)
    expect(tracking.value).toBe(false)
    expect(position.value).toBeNull()
  })

  it("turns off when the permission is denied", async () => {
    const onDenied = vi.fn()
    start({ onDenied })
    fail({ code: 3, PERMISSION_DENIED })
    await vi.waitFor(() => expect(tracking.value).toBe(true))
    fail({ code: PERMISSION_DENIED, PERMISSION_DENIED })
    await vi.waitFor(() => expect(tracking.value).toBe(false))
    expect(onDenied).toHaveBeenCalledOnce()
  })
})
