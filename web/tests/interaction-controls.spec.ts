import path from "node:path";
import { expect, test, type Page } from "@playwright/test";

async function open(page: Page, fixture: string, overflow = false) {
  await page.getByLabel("Fixture").selectOption(fixture);
  await page.getByLabel("Lifecycle").selectOption(overflow ? "Overflow" : "Normal");
  await expect(page.getByTestId("contextual-decision")).toBeVisible();
}

async function submit(page: Page) {
  await page.getByTestId("submit-choice").press("Enter");
  await expect(page.locator("pre")).toHaveCount(1);
  return JSON.parse(await page.locator("pre").innerText()).choices;
}

test.describe("@interaction-lab general controls", () => {
  test.use({ actionTimeout: 8_000 });
  test.beforeEach(async ({ page }) => {
    await page.goto("/tabletop-showcase?showcase=1&lab=1");
  });

  test("decline, scalar reference and ordered references have independent answer shapes", async ({ page }) => {
    await open(page, "confirm");
    await page.getByRole("radio", { name: "Decline" }).press("Space");
    expect(await submit(page)).toEqual({ pay: false });
    await open(page, "reference");
    await page.getByTestId("choice-card").selectOption("A19");
    expect(await submit(page)).toEqual({ card: "A19" });
    await open(page, "references");
    await page.getByTestId("choice-objects-A18").press("Space");
    await page.getByTestId("choice-objects-A19").press("Space");
    expect(await submit(page)).toEqual({ objects: ["A18", "A19"] });
    await open(page, "order");
    await page.getByRole("button", { name: /item 2 of 3, earlier/ }).press("Enter");
    expect(await submit(page)).toEqual({ cards: ["A18", "A17", "A19"] });
  });

  test("jump through a long order and keep keyboard focus across pages", async ({ page }, info) => {
    await page.setViewportSize({ width: 390, height: 760 });
    await open(page, "order", true);
    const rows = page.locator(".choice-order li");
    await expect(rows).toHaveCount(8);
    await page.getByRole("button", { name: "Move item 1 to position", exact: true }).press("Enter");
    const jump = page.getByRole("spinbutton", { name: "Position" });
    await jump.fill("65");
    if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
      await page.screenshot({ path: path.join(process.env.NP_LAB_CAPTURE, "order-jump.png") });
    }
    await jump.press("Enter");
    await expect(rows).toHaveCount(1);
    await expect(page.getByRole("button", { name: "Move item 65 to position" })).toBeFocused();
    await rows.getByRole("button", { name: /earlier/ }).press("Enter");
    await expect(page.getByRole("button", { name: "Move item 64 to position" })).toBeFocused();
    const { cards } = await submit(page);
    expect(cards).toHaveLength(65);
    expect(new Set(cards).size).toBe(65);
    expect(cards.slice(-2)).toEqual(["A17", "A81"]);
  });

  test("mana output and selected pool lots keep distinct quantities", async ({ page }) => {
    await open(page, "mana");
    await page.getByRole("spinbutton", { name: "U mana to add" }).fill("2");
    await page.getByRole("spinbutton", { name: "G mana to add" }).press("ArrowUp");
    expect(await submit(page)).toEqual({ mana: { U: 2, G: 1 } });
    await open(page, "pool", true);
    await page.locator(".mana-pool summary").press("Enter");
    await page.getByRole("spinbutton", { name: "U · Source 1", exact: true }).press("ArrowUp");
    await page.getByLabel("Visible rows").selectOption("8");
    await page.getByRole("spinbutton", { name: "U · Source 65", exact: true }).fill("2");
    expect(await submit(page)).toEqual({ mana_pool_payment: { "lot-A17": 1, "lot-A81": 2 } });
  });

  test("changing X revalidates the original mana split before submission", async ({ page }) => {
    await open(page, "storage");
    const x = page.getByTestId("choice-x");
    const red = page.getByRole("spinbutton", { name: "R mana to add" });
    const green = page.getByRole("spinbutton", { name: "G mana to add" });
    await x.fill("3");
    await red.fill("1");
    await green.fill("2");
    await expect(page.locator(".mana-modes")).toContainText("3 of 3 assigned");
    await x.fill("1");
    await expect(page.locator(".mana-modes")).toContainText("3 of 1 assigned");
    await page.getByTestId("submit-choice").press("Enter");
    await expect(page.locator("pre")).toHaveCount(0);
    await page.getByRole("button", { name: "Clear allocation" }).press("Enter");
    await green.press("ArrowUp");
    expect(await submit(page)).toEqual({ x: 1, mana_output: { G: 1 } });
  });

  test("large combat splits retain all off-page sources without permitting excess damage", async ({ page }) => {
    await page.setViewportSize({ width: 1024, height: 520 });
    await open(page, "combat", true);
    const fields = page.locator(".damage-assignments");
    await expect(fields.locator(".damage-source")).toHaveCount(8);
    await page.getByLabel("Visible rows").selectOption("8");
    await fields.getByRole("spinbutton", { name: /damage to Seat B/ }).fill("3");
    await page.getByTestId("submit-choice").press("Enter");
    await expect(page.locator("pre")).toHaveCount(0);
    await expect(page.getByRole("alert")).toContainText("5 damage");
    await fields.getByRole("spinbutton", { name: /damage to Seat C/ }).fill("2");
    const { assignments } = await submit(page);
    expect(assignments).toHaveLength(66);
    expect(assignments[0]).toEqual({ source: "A17", target: "B", amount: 5 });
    expect(assignments.slice(-2)).toEqual([
      { source: "A81", target: "B", amount: 3 }, { source: "A81", target: "C", amount: 2 },
    ]);
  });

  test("inspect scenario boundaries and switch directly to the matching control", async ({ page }, info) => {
    await page.setViewportSize({ width: 390, height: 740 });
    await page.getByRole("button", { name: "Catalogue", exact: true }).press("Enter");
    const dialog = page.getByRole("dialog", { name: "Interaction catalogue" });
    const filter = dialog.getByLabel("Catalogue section");
    const search = dialog.getByRole("searchbox");
    await filter.selectOption("Decision");
    await expect(dialog.getByRole("status")).toHaveText("1–10 of 46");
    await search.fill("graveyard.order");
    await expect(dialog.locator("summary").first()).toContainText("graveyard.order");
    await filter.selectOption("Scenario");
    await search.fill("NP-FX-008");
    await dialog.locator("summary").first().press("Enter");
    await expect(dialog.getByRole("heading", { name: "Boundary cases" })).toBeVisible();
    await expect(dialog).toContainText("18446744073709551616");
    expect(await dialog.evaluate(node => node.scrollWidth <= node.clientWidth)).toBe(true);
    if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium")
      await page.screenshot({ path: path.join(process.env.NP_LAB_CAPTURE, "catalogue-scenario.png") });
    await filter.selectOption("Control");
    await search.fill("mana_modes");
    await dialog.locator("summary").first().press("Enter");
    await dialog.getByRole("button", { name: "Open example · Variable mana output" }).press("Enter");
    await expect(page.getByTestId("choice-x")).toBeVisible();
  });

  test("cross the row capacity and preserve distant identities among two thousand items", async ({ page }, info) => {
    await page.setViewportSize({ width: 390, height: 740 });
    await open(page, "order", true);
    const size = page.getByRole("combobox", { name: "Items", exact: true });
    const rows = page.locator(".choice-order li");
    for (const count of [7, 8, 9, 500, 2000]) {
      await size.selectOption(String(count));
      await expect(rows).toHaveCount(Math.min(count, 8));
      await expect(page.getByLabel("Visible rows")).toHaveCount(count > 8 ? 1 : 0);
    }
    await page.getByRole("button", { name: "Move item 1 to position", exact: true }).press("Enter");
    const position = page.getByRole("spinbutton", { name: "Position" });
    await position.fill("2000");
    await position.press("Enter");
    await expect(page.getByRole("button", { name: "Move item 2000 to position" })).toBeFocused();
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true);
    if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium")
      await page.screenshot({ path: path.join(process.env.NP_LAB_CAPTURE, "order-2000.png") });
    const { cards } = await submit(page);
    expect(cards).toHaveLength(2000);
    expect(new Set(cards).size).toBe(2000);
    expect(cards[0]).toBe("A18");
    expect(cards.slice(-2)).toEqual(["A2016", "A17"]);
  });
});
