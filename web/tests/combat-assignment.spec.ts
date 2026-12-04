import { expect, test, type Page } from "@playwright/test";

async function mount(page: Page, width: number, height: number, sources = 16, blocking = true) {
  await page.setViewportSize({ width, height });
  await page.route(/\/api\/v1\/cards\/.+\/image\?/, (route) => route.fulfill({
    contentType: "image/svg+xml",
    body: '<svg xmlns="http://www.w3.org/2000/svg" width="90" height="50"/>',
  }));
  await page.goto("/");
  await page.evaluate(async ({ sources, blocking }) => {
    const support = "/tests/support/combat-assignment-surface.tsx";
    (await import(support)).mountCombatAssignmentSurface(sources, blocking);
  }, { sources, blocking });
  const dialog = page.getByRole("dialog", { name: "Combat assignments" });
  const expand = page.getByRole("button", { name: "Expand choice", exact: true });
  await expect(dialog.or(expand)).toBeVisible();
  if (await expand.isVisible()) await expand.click();
  return dialog;
}

test("@browser-rules @combat desktop combat banks retain live stats, keyboard and drag assignments", async ({ page }) => {
  const dialog = await mount(page, 1440, 900);
  const sources = dialog.getByRole("group", { name: "Eligible blockers" });
  const targets = dialog.getByRole("group", { name: "Incoming attackers" });
  await expect(sources.locator(".combat-source")).toHaveCount(16);
  await expect(targets.locator(".combat-destination")).toHaveCount(8);
  await expect(sources.getByRole("button", { name: "Next Eligible blockers page" })).toHaveCount(0);
  const source = sources.getByRole("button", { name: "Select Gravecrawler", exact: true });
  const target = targets.getByRole("button", { name: "Assign to Marionette Apprentice", exact: true });
  await expect(source.getByTestId("combat-card-stats")).toHaveText("2/1");
  await expect(target.getByTestId("combat-card-stats")).toHaveText("1/2");
  await expect(source).toHaveAccessibleDescription("Current power and toughness 2/1 Unassigned");
  await expect(target).toHaveAccessibleDescription("Current power and toughness 1/2");
  await expect(source).toHaveAttribute("title", "Gravecrawler");
  await expect(source.locator(".combat-fallback")).toHaveCount(0);
  await source.press("Enter");
  await expect(target).toBeFocused();
  await page.keyboard.press("Enter");
  const other = sources.getByRole("button", { name: "Select Bloom Tender", exact: true });
  await other.dragTo(target);
  const assigned = targets.getByRole("group", { name: "Assigned", exact: true });
  await expect(assigned.getByRole("button")).toHaveCount(2);
  await assigned.getByRole("button", { name: "Remove Gravecrawler from Marionette Apprentice" }).click();
  await expect(source).toHaveAccessibleDescription("Current power and toughness 2/1 Unassigned");
  await dialog.getByRole("button", { name: "Confirm blockers", exact: true }).click();
  await expect(page.locator("body")).toHaveAttribute("data-combat-choices", JSON.stringify({ A2: ["B1"] }));
});

test("@browser-rules @combat narrow combat keeps the footer separate and the last attacker reachable", async ({ page }) => {
  const dialog = await mount(page, 320, 680, 16, false);
  const sources = dialog.getByRole("group", { name: "Eligible attackers" });
  await expect(sources.locator(".combat-source")).toHaveCount(16);
  await expect(dialog.getByRole("group", { name: "Defenders" }).locator(".combat-destination")).toHaveCount(3);
  const geometry = await dialog.evaluate((element) => {
    const fields = element.querySelector<HTMLElement>(".contextual-fields")!;
    const footer = element.querySelector("footer")!;
    return {
      overlap: fields.getBoundingClientRect().bottom > footer.getBoundingClientRect().top,
      overflow: fields.scrollWidth > fields.clientWidth || element.scrollWidth > element.clientWidth,
      footerBottom: footer.getBoundingClientRect().bottom,
    };
  });
  expect(geometry).toMatchObject({ overlap: false, overflow: false });
  expect(geometry.footerBottom).toBeLessThan(680);
  await sources.getByTestId("combat-source-A16").click();
  await dialog.getByRole("button", { name: "Assign to Seat D, 40 life", exact: true }).click();
  await dialog.getByRole("button", { name: "Confirm attackers", exact: true }).click();
  await expect(page.locator("body")).toHaveAttribute("data-combat-choices", JSON.stringify({ A16: "D" }));
});

test("@browser-rules @combat large source and assignment groups remain individually navigable", async ({ page }) => {
  const dialog = await mount(page, 1000, 720, 49, false);
  const sources = dialog.getByRole("group", { name: "Eligible attackers" });
  await expect(sources.locator(".combat-source")).toHaveCount(36);
  await sources.getByRole("button", { name: "Next Eligible attackers page" }).click();
  await expect(sources.locator(".combat-source")).toHaveCount(13);
  const last = sources.getByTestId("combat-source-A49");
  await last.click();
  const defender = dialog.getByRole("button", { name: "Assign to Seat B, 36 life", exact: true });
  await defender.click();
  await dialog.getByRole("button", { name: "Assign all available attackers to Seat B, 36 life" }).click();
  await expect(dialog.getByRole("status")).toHaveText("0 of 49 attackers unassigned");
  await expect(last).toHaveAccessibleDescription("Current power and toughness 2/1 1 assigned");
  const assigned = dialog.getByRole("group", { name: "Assigned", exact: true });
  await expect(assigned.locator(".combat-connections button")).toHaveCount(3);
  await assigned.getByRole("button", { name: "Next Assigned page" }).click();
  await assigned.getByRole("button", { name: "Remove Arcum Dagsson from Seat B, 36 life", exact: true }).click();
  await dialog.getByRole("button", { name: "Confirm attackers", exact: true }).click();
  const submitted = JSON.parse((await page.locator("body").getAttribute("data-combat-choices"))!);
  expect(Object.keys(submitted)).toHaveLength(48);
  expect(submitted.A4).toBeUndefined();
  expect(submitted.A49).toBe("B");
});
