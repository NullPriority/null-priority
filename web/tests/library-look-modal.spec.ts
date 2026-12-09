import { expect, test, type Page } from "@playwright/test";

async function install(page: Page, operation: "scry" | "surveil", count: 1 | 3, authorized = true, useCache = false) {
  if (!useCache) await page.route("**/api/v1/cards/**", (route) => route.abort());
  await page.goto("/");
  await page.evaluate(async ({ operation, count, authorized, useCache }) => {
    const modulePath = "/tests/support/library-look-modal.tsx";
    const fixture = await import(/* @vite-ignore */ modulePath);
    fixture.mountLibraryLook(operation, count, authorized, useCache);
  }, { operation, count, authorized, useCache });
}

for (const { operation, count } of [{ operation: "scry", count: 1 }, { operation: "surveil", count: 3 }] as const) {
  test(`${operation} reuses approved WebPs from the match cache for private cards`, async ({ page }) => {
    const game = "/api/v1/games/" + "a".repeat(32) + "/artwork";
    const faces = Array.from({ length: count }, (_, index) => ({
      seat: "A", oracle: `0000000${index + 1}`, face: 0, asset: `preview-${index}`, path: `/library-look-art/${index}`,
    }));
    const fetched: string[] = [];
    const bypassed: string[] = [];
    await page.route(`**${game}/status`, (route) => route.fulfill({
      json: { active: true, epoch: 0, saved_version: "1", approved_seats: ["A"] },
    }));
    await page.route(`**${game}/preload`, (route) => route.fulfill({ json: { version: "1", faces, originals: [] } }));
    await page.route("**/library-look-art/*", (route) => {
      const url = new URL(route.request().url());
      fetched.push(url.pathname);
      expect(url.searchParams.get("preview_width")).toBe("488");
      return route.fulfill({ json: {
        webp: "UklGRjQAAABXRUJQVlA4ICgAAABwAQCdASoBAAEAAUAmJaACdAGIQAD+9j/YMttoff/JT/7yv9d2zAAA",
        card: { name: "Private card", artwork_kind: "full_card" },
      } });
    });
    for (const path of ["**/api/v1/cards/**", `**${game}/image?**`]) await page.route(path, (route) => {
      bypassed.push(new URL(route.request().url()).pathname);
      return route.abort();
    });
    await install(page, operation, count, true, true);
    const dialog = page.getByRole("dialog");
    await expect(dialog.locator('.card-tile img[src^="data:image/webp"]')).toHaveCount(count);
    if (count > 1) {
      await dialog.getByRole("combobox", { name: /destination for Private Forest/ }).focus();
      const preview = dialog.getByTestId("hover-card-preview");
      await expect(preview.getByLabel("Oracle text")).toHaveText("Canonical!");
      await expect(preview.locator('img[src^="data:image/webp"]')).toHaveCount(1);
    }
    expect(fetched.toSorted()).toEqual(faces.map((face) => face.path).toSorted());
    expect(bypassed).toEqual([]);
  });
}

test("modal Scry preserves typed ordering across keyboard, dragging, and reopening", async ({ page }) => {
  await page.setViewportSize({ width: 500, height: 420 });
  await install(page, "scry", 3);
  const dialog = page.getByRole("dialog", { name: "Scry", exact: true });
  const confirm = dialog.getByRole("button", { name: "Confirm order" });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("heading", { name: "Scry" })).toBeFocused();
  await expect(confirm).toBeInViewport();
  const top = dialog.locator(".choice-partition-group").filter({ hasText: "Top of library" });
  const bottom = dialog.locator(".choice-partition-group").filter({ hasText: "Bottom of library" });
  await expect(top.locator(".card-tile")).toHaveCount(3);
  await dialog.getByRole("combobox", { name: /destination for Private Forest/ }).focus();
  await expect(dialog.locator(".floating-card-preview")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  const reopen = page.getByRole("button", { name: "Show choice" });
  await expect(reopen).toBeFocused();
  await expect(page.locator("body")).not.toHaveAttribute("data-answer", /./);
  await reopen.press("Enter");
  await top.locator('li[data-card-ref="A901"]').dragTo(bottom);
  await expect(bottom.locator('li[data-card-ref="A901"]')).toBeVisible();
  await top.getByRole("button", { name: /Move Private Swamp.*earlier/ }).press("Enter");
  await confirm.click();
  await expect(page.locator("body")).toHaveAttribute("data-answer", JSON.stringify({
    action: "choose", choices: { cards: { top: ["A903", "A902"], bottom: ["A901"] } },
  }));
});

test("modal Surveil keeps private destinations and submits exact graveyard order", async ({ browser, page }) => {
  await page.setViewportSize({ width: 375, height: 440 });
  await install(page, "surveil", 3);
  const dialog = page.getByRole("dialog", { name: "Surveil", exact: true });
  await expect(dialog).toBeVisible();
  await expect(dialog.getByRole("button", { name: "Confirm order" })).toBeInViewport();
  await expect(dialog.getByText("Bottom of library", { exact: true })).toHaveCount(0);
  await dialog.getByRole("combobox", { name: /destination for Private Island/ }).selectOption("graveyard");
  await dialog.getByRole("combobox", { name: /destination for Private Swamp/ }).selectOption("graveyard");
  await dialog.getByRole("button", { name: "Minimize choice" }).click();
  await page.getByRole("button", { name: "Show choice" }).click();
  const graveyard = dialog.locator(".choice-partition-group").filter({ hasText: "Graveyard" });
  await expect(graveyard.locator("li")).toHaveCount(2);
  await graveyard.getByRole("button", { name: /Move Private Swamp.*earlier/ }).press("Enter");
  await dialog.getByRole("button", { name: "Confirm order" }).click();
  await expect(page.locator("body")).toHaveAttribute("data-answer", JSON.stringify({
    action: "choose", choices: { cards: { top: ["A902"], graveyard: ["A903", "A901"] } },
  }));
  const spectator = await browser.newPage();
  try {
    await install(spectator, "surveil", 3, false);
    await expect(spectator.getByRole("dialog")).toHaveCount(0);
    await expect(spectator.locator("body")).not.toContainText("Private Forest");
  } finally {
    await spectator.close();
  }
});

test("single-card choices retain immediate typed destinations", async ({ page }) => {
  await install(page, "scry", 1);
  const scry = page.getByRole("dialog", { name: "Scry", exact: true });
  await expect(scry.locator(".scry-preview .card-tile")).toContainText("Private Island");
  await scry.getByRole("button", { name: "Bottom", exact: true }).click();
  await expect(page.locator("body")).toHaveAttribute("data-answer", JSON.stringify({
    action: "choose", choices: { cards: { top: [], bottom: ["A901"] } },
  }));
  await install(page, "surveil", 1);
  await page.getByRole("dialog", { name: "Surveil", exact: true }).getByRole("button", { name: "Graveyard", exact: true }).click();
  await expect(page.locator("body")).toHaveAttribute("data-answer", JSON.stringify({
    action: "choose", choices: { cards: { top: [], graveyard: ["A901"] } },
  }));
});
