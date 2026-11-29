import { expect, test, type Page } from "@playwright/test";

async function mount(page: Page, mode: string, imageAvailable = true) {
  await page.route(/\/api\/v1\/cards\/.+\/image\?/, (route) => imageAvailable ? route.fulfill({
    contentType: "image/svg+xml",
    body: '<svg xmlns="http://www.w3.org/2000/svg" width="63" height="88"/>',
  }) : route.fulfill({ status: 404 }));
  await page.goto("/");
  await page.evaluate(async (mode) => {
    const support = "/tests/support/card-condition-surface.tsx";
    (await import(support)).mountCardConditionSurface(mode);
  }, mode);
  return page.getByRole("region", { name: "Card condition", exact: true });
}

test("@browser-rules card viewer identifies projected counters separately from damage and temporary stats", async ({ page }) => {
  const conditions = await mount(page, "viewer");
  await expect(conditions.getByText("Current 6/5", { exact: true })).toBeVisible();
  await expect(conditions.getByText("2 damage marked", { exact: true })).toBeVisible();
  await expect(conditions.getByText("Temporary +2 power, −1 toughness", { exact: true })).toBeVisible();
  const counters = conditions.getByRole("list", { name: "Counters", exact: true });
  await expect(counters.getByRole("listitem")).toHaveCount(15);
  await expect(counters.locator('[data-counter-name="+1/+1"]')).toContainText("Each counter increases power and toughness by 1.");
  await expect(counters.locator('[data-counter-name="+0/+2"]')).toContainText("Each counter increases toughness by 2.");
  const indestructible = counters.locator('[data-counter-name="indestructible"]');
  await expect(indestructible).toContainText("2 ×");
  await expect(indestructible).toContainText("Cannot be destroyed, including by lethal damage.");
  await expect(indestructible.locator(".ms-ability-indestructible")).toHaveAttribute("aria-hidden", "true");
  await expect(counters.locator('[data-counter-name="vigilance"] .ms-ability-vigilance')).toHaveCount(1);
  await expect(counters.locator('[data-counter-name="shadow"]')).toContainText("only by creatures with shadow");
  await expect(counters.locator('[data-counter-name="shadow"] .ms')).toHaveCount(0);
  const unknown = counters.locator('[data-counter-name="journey of remembrance"]');
  await expect(unknown).toHaveText("1 ×journey of remembrance");
  await expect(unknown.locator(".ms")).toHaveCount(0);
  for (const [name, detail] of Object.entries({
    lore: "On a Saga", loyalty: "On a planeswalker", defense: "On a battle",
    shield: "is prevented if possible", stun: "would untap", finality: "exile it instead",
  })) await expect(counters.locator(`[data-counter-name="${name}"]`)).toContainText(detail);
  await expect(counters.locator('[data-counter-name="wish"], [data-counter-name="oil"]')).toHaveText(["2 ×wish", "3 ×oil"]);
  await expect(counters.locator('[data-counter-name="menace"], [data-counter-name="trample"], [data-counter-name="deathtouch"], .ms-ability-flying')).toHaveCount(0);
  await expect(counters.getByText("2 damage marked", { exact: true })).toHaveCount(0);
  await expect(counters.getByText("Temporary +2 power, −1 toughness", { exact: true })).toHaveCount(0);
});

test("@browser-rules card viewer keeps conditions current-face only and preserves the art fallback", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 700 });
  const conditions = await mount(page, "viewer", false);
  const viewer = page.getByTestId("card-inspector-expanded");
  await expect(viewer.getByText("Card art unavailable", { exact: true })).toBeVisible();
  await expect(conditions.getByText("very-long-unknown-label-that-must-wrap-at-phone-width", { exact: true })).toBeVisible();
  const overflow = await conditions.evaluate((element) => element.scrollWidth > element.clientWidth);
  expect(overflow).toBe(false);
  await viewer.getByRole("button", { name: "Westvale Cult Leader" }).click();
  await expect(conditions).toHaveCount(0);
  await expect(viewer.getByText(/power and toughness are each equal/)).toBeVisible();
  await viewer.getByRole("button", { name: "Hanweir Militia Captain" }).click();
  await expect(conditions.getByText("Current 6/5", { exact: true })).toBeVisible();
});

test("@browser-rules face-down and hover card viewers retain their visibility boundaries", async ({ page }) => {
  const hidden = await mount(page, "face-down");
  const viewer = page.getByTestId("card-inspector-expanded");
  await expect(viewer.getByText("Face-down card", { exact: true })).toBeVisible();
  await expect(viewer.getByText("This card’s identity is hidden.", { exact: true })).toBeVisible();
  await expect(viewer.locator("img")).toHaveCount(0);
  await expect(viewer.getByRole("button", { name: "Westvale Cult Leader" })).toHaveCount(0);
  await expect(hidden.getByText("Current 2/2", { exact: true })).toBeVisible();
  await expect(hidden.locator('[data-counter-name="vigilance"]')).toContainText("1 ×");

  const compact = await mount(page, "hover");
  await expect(page.getByTestId("hover-card-preview")).toBeVisible();
  await expect(compact.locator('[data-counter-name="shadow"]')).toContainText("1 ×");
  await expect(compact.locator('[data-counter-name="shadow"] .card-inspector-counter-detail')).toHaveCount(0);
});
