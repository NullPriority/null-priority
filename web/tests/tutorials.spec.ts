import { expect, test } from "@playwright/test";

test("@browser-lifecycle tutorial deck selection is private and checks access before any bot setup", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  let access = false;
  const writes: string[] = [];
  await page.route("**/me/permissions", r => r.fulfill({ json: {
    permissions: access ? ["match.codex"] : [], has_match_roles: false,
  } }));
  await page.route("**/api/v1/rooms**", async r => {
    if (r.request().method() === "GET") return r.fallback();
    writes.push(r.request().method());
    await r.abort();
  });
  await page.goto("/tabletop");
  await page.getByTestId("display-name").fill("First table");
  await page.getByTestId("create-guest").click();
  await page.getByRole("link", { name: "Tutorials", exact: true }).click();
  await page.getByRole("link", { name: "Play your first match" }).click();
  await expect(page.getByText(/needs permission to host Codex/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Set up private match" })).toHaveCount(0);
  access = true;
  await page.reload();
  await expect(page.getByRole("button", { name: "Set up private match" })).toBeEnabled();
  await page.getByRole("button", { name: /Krenko, Mob Boss/ }).click();
  await expect(page.getByRole("combobox", { name: "Opponent" })).toHaveValue("Tall Timber");
  await page.getByRole("button", { name: "Four players" }).click();
  await expect(page.getByRole("listitem")).toHaveCount(4);
  await expect(page.getByRole("button", { name: "Set up private match" })).toBeInViewport();
  await page.getByRole("button", { name: "Home" }).click();
  await expect(page.getByRole("heading", { name: "Find your table" })).toBeVisible();
  expect(writes).toEqual([]);
});
