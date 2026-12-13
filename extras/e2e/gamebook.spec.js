import {
  BASE_URL,
  GAMEBOOK_API,
  expect,
  gameTest as test,
  readFixture,
} from "./support/test.js"

const EDITOR = ".tiptap"

const formItem = (page, label) =>
  page.locator(".n-form-item").filter({
    has: page.locator(".n-form-item-label", { hasText: label }),
  })

test.describe("game book", () => {
  test("lists and finds the chef's private game", async ({ page, game }) => {
    await page.goto("/sbornik/")
    await page.getByPlaceholder("Hledej v textu").fill(game.name)

    await expect(page).toHaveURL(/search=/)
    const card = page.locator(".game-card", { hasText: game.name })
    await expect(card).toHaveCount(1)
    await expect(page.locator(".game-card")).toHaveCount(1)
    await card.getByRole("link", { name: game.name }).click()
    await expect(page.getByRole("heading", { name: game.name, level: 1 })).toBeVisible()
  })

  test("adds a favourite and writes and deletes a comment with a file", async ({
    page,
    game,
  }) => {
    await page.goto(`/sbornik/program/${game.id}/`)

    await page.getByRole("button", { name: "Oblíbený" }).click()
    await expect(page.getByRole("button", { name: "Oblíbený" })).toHaveAttribute(
      "aria-pressed",
      "true",
    )
    await expect(page.getByTitle("Oblíbili si")).toHaveText(/1/)

    await page.getByPlaceholder("Napiš komentář…").fill("Hráli jsme to v lese.")
    await page.locator("input[type=file]").setInputFiles({
      name: "plan.png",
      mimeType: "image/png",
      buffer: readFixture("upload/red-pixel.png"),
    })
    await page.getByRole("button", { name: "Okomentovat" }).click()
    const comment = page.locator(".comment", { hasText: "Hráli jsme to v lese." })
    await expect(comment.getByRole("link", { name: /plan.*\.png/ })).toBeVisible()

    await page.reload()
    await comment.getByRole("button", { name: "Smazat komentář" }).click()
    await page.locator(".n-dialog").getByRole("button", { name: "Smazat" }).click()
    await expect(comment).toHaveCount(0)
  })

  test("creates a game through the form", async ({ page, api }) => {
    const name = `e2e-new-${Date.now()}`
    await page.goto("/sbornik/program/vytvorit/")

    await formItem(page, "Název").locator("input").fill(name)
    await formItem(page, "Krátké představení").locator("textarea").fill("Krátce o hře")
    const selects = page.locator(".n-form-item").filter({
      has: page.locator(".n-form-item-label__asterisk"),
    })
    const openMenu = page.locator(".n-base-select-menu:visible")
    for (const select of await selects.locator(".n-base-selection").all()) {
      await select.click()
      await openMenu.locator(".n-base-select-option").first().click()
      await page.keyboard.press("Escape")
      await expect(openMenu).toHaveCount(0)
    }
    await formItem(page, "Pravidla").locator(EDITOR).fill("Pravidla hry")
    await page.getByRole("button", { name: "Uložit" }).click()

    await expect(page).toHaveURL(/\/sbornik\/program\/\d+\/$/)
    await expect(page.getByRole("heading", { name })).toBeVisible()
    await expect(page.getByText("Pravidla hry")).toBeVisible()
    await expect(page.getByText("neveřejný").first()).toBeVisible()

    const id = page.url().match(/program\/(\d+)\//)[1]
    await api.delete(`${GAMEBOOK_API}/games/${id}/`)
  })

  test("edits a game and attaches a file", async ({ page, game }) => {
    await page.goto(`/sbornik/program/${game.id}/upravit/`)

    await formItem(page, "Název").locator("input").fill(`${game.name}!`)
    await page.locator("input[type=file]").setInputFiles({
      name: "sifra.pdf",
      mimeType: "application/pdf",
      buffer: Buffer.from("%PDF-1.4"),
    })
    await page.getByRole("button", { name: "Uložit" }).click()

    await expect(page.getByRole("heading", { name: `${game.name}!` })).toBeVisible()
    await expect(page.getByRole("link", { name: /sifra.*\.pdf/ })).toBeVisible()
  })

  test("signed out, a private game is hidden and writing asks to sign in", async ({
    browser,
    game,
  }) => {
    // a manual context still takes the signed-in storageState of the fixtures
    const context = await browser.newContext({
      baseURL: BASE_URL,
      storageState: { cookies: [], origins: [] },
    })
    const page = await context.newPage()

    await page.goto("/sbornik/program/vytvorit/")
    await expect(page).toHaveURL(/\/sbornik\/prihlaseni\/\?next=/)

    const response = await page.request.get(`${GAMEBOOK_API}/games/${game.id}/`)
    expect(response.status()).toBe(404)
    await context.close()
  })
})
