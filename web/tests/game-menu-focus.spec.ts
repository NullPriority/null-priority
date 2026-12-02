import { expect, test } from "@playwright/test";

test("@browser-rules Escape closes the current game menu and returns keyboard focus to its trigger", async ({ page }) => {
  await page.route("**/api/v1/system", (route) => route.fulfill({ json: { card_data: { ready: false } } }));
  await page.goto("/");
  await page.evaluate(async () => {
    const support = "/tests/support/game-menu-surface.tsx";
    (await import(support)).mountGameMenuSurface();
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") document.body.dataset.tableEscapeCount =
        String(Number(document.body.dataset.tableEscapeCount ?? 0) + 1);
    });
  });

  const trigger = page.getByTestId("open-game-menu");
  const menu = page.locator(".game-menu");
  const sections = page.getByRole("group", { name: "Game menu sections" });
  const match = sections.getByRole("button", { name: "Match", exact: true });
  const tableSettings = sections.getByRole("button", { name: "Table settings", exact: true });
  const about = sections.getByRole("button", { name: "About", exact: true });
  const aboutPanel = page.getByRole("region", { name: "About Null Priority", exact: true });

  await trigger.focus();
  await page.keyboard.press("Enter");
  await expect(match).toHaveAttribute("aria-pressed", "true");
  await page.keyboard.press("Tab");
  await expect(match).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(tableSettings).toBeFocused();
  await page.keyboard.press("Space");
  await expect(tableSettings).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("button", { name: "Fixture match action" })).toHaveCount(0);
  const setting = page.getByRole("button", { name: "Fixture setting" });
  await expect(setting).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(about).toBeFocused();
  await page.keyboard.press("Tab");
  await expect(setting).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(menu).toHaveAttribute("open", "");
  await expect(setting).toBeFocused();
  await expect(page.locator("body")).toHaveAttribute("data-table-escape-count", "1");

  await page.keyboard.press("Shift+Tab");
  await expect(about).toBeFocused();
  await page.keyboard.press("Enter");
  await page.keyboard.press("Tab");
  await expect(aboutPanel.getByRole("button", { name: "Export playtest feedback" })).toBeFocused();

  await page.keyboard.press("Escape");
  await expect(menu).not.toHaveAttribute("open", "", { timeout: 3000 });
  await expect(trigger).toBeFocused();
  await expect(page.locator("body")).toHaveAttribute("data-table-escape-count", "1");

  await page.keyboard.press("Enter");
  await expect(match).toHaveAttribute("aria-pressed", "true");
  await expect(page.getByRole("button", { name: "Fixture match action" })).toBeVisible();

  const outside = page.getByRole("button", { name: "Outside menu" });
  await outside.focus();
  await page.keyboard.press("Escape");
  await expect(menu).toHaveAttribute("open", "");
  await expect(outside).toBeFocused();
  await expect(page.locator("body")).toHaveAttribute("data-table-escape-count", "2");
});
