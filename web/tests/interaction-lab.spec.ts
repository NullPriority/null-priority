import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

const route = "/tabletop-showcase?showcase=1&lab=1";
const fixture = (page: Page, name: string) => page.getByRole("combobox", { name: "Fixture" }).selectOption(name);
const phase = (page: Page, name: string) => page.getByLabel("Lifecycle").selectOption(name);

test.describe("@interaction-lab", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto(route);
    await expect(page.getByRole("heading", { name: "Interaction lab" })).toBeVisible();
  });

  test("private retry preserves the entire command and releases no draft to spectators", async ({ page }) => {
    const requests: string[] = [];
    page.on("request", request => { if (request.method() === "POST") requests.push(request.url()); });
    await fixture(page, "secret");
    await phase(page, "Reconnect");
    const raw = "9007199254740993";
    await page.getByTestId("choice-number").fill(raw);
    await page.getByTestId("submit-choice").press("Enter");
    await page.getByRole("button", { name: "Retry original command" }).press("Enter");
    await expect(page.locator("pre")).toHaveCount(2);
    const [first, second] = await page.locator("pre").allTextContents();
    expect(first).toBe(second);
    expect(JSON.parse(first).choices).toEqual({ number: raw });
    await page.getByLabel("Perspective").selectOption("Spectator");
    await expect(page.getByTestId("choice-number")).toHaveCount(0);
    await expect(page.locator("body")).not.toContainText(raw);
    await expect(page.locator("pre")).toHaveCount(0);
    await phase(page, "Completed");
    await expect(page.getByRole("region", { name: "Results" })).toContainText(raw);
    expect(requests).toEqual([]);
  });

  test("rejection permits a fresh identity and public ballots remain distinct", async ({ page }) => {
    await fixture(page, "vote");
    await phase(page, "Rejected");
    for (const vote of ["chaos", "planeswalk"]) {
      await page.getByTestId("choice-choice").selectOption(vote);
      await page.getByTestId("submit-choice").click();
      await expect(page.getByRole("alert")).toContainText("Choice rejected");
    }
    const [a, b] = (await page.locator("pre").allTextContents()).map(text => JSON.parse(text));
    expect(a.command_id).not.toEqual(b.command_id);
    expect([a.choices, b.choices]).toEqual([{ choice: "chaos" }, { choice: "planeswalk" }]);
    await phase(page, "Completed");
    await expect(page.getByRole("region", { name: "Results" })).toContainText("Result — chaos");
  });

  test("adaptive control fixtures and repeated mode identities", async ({ page }) => {
    await phase(page, "Empty");
    await expect(page.getByTestId("decision-panel")).toHaveCount(0);
    await phase(page, "Normal");
    await fixture(page, "modes");
    await page.getByTestId("choice-mode-mode_1").check();
    await page.getByTestId("choice-mode-mode_1_repeat_2").check();
    await page.getByTestId("submit-choice").press("Enter");
    await expect(page.locator("pre")).toContainText("mode_1_repeat_2");
  });

  test("piles, allocations, copy slots and large integers submit typed answers", async ({ page }) => {
    async function answer() {
      await page.getByTestId("submit-choice").click();
      await expect(page.locator("pre")).toBeVisible({ timeout: 3000 });
      return JSON.parse(await page.locator("pre").innerText()).choices;
    }
    await fixture(page, "scry");
    await page.getByTestId("choice-cards-A18").selectOption("bottom");
    expect(await answer()).toEqual({ cards: { top: ["A17", "A19"], bottom: ["A18"] } });
    await page.getByLabel("Perspective").selectOption("Spectator");
    await expect(page.locator("body")).not.toContainText("Tidecaller");
    await page.getByLabel("Perspective").selectOption("Actor");
    await fixture(page, "copies");
    await page.getByTestId("choice-copy-0-slot-1").selectOption("A19");
    expect(await answer()).toEqual({ copy_targets: [[{ retain: 0 }, { group: "target", ref: "A19" }]] });
    await fixture(page, "number");
    await page.getByTestId("choice-number").fill("987654321");
    expect(await answer()).toEqual({ number: 987654321 });
    await fixture(page, "allocation");
    await page.getByTestId("choice-target-B").check();
    await page.getByTestId("choice-target-D").check();
    await page.getByTestId("choice-x").fill("5");
    expect(await answer()).toEqual({
      x: 5, targets: { target: ["B", "D"] }, damage_allocation: { B: 4, D: 1 },
    });
  });
  test("short keyboard overflow and review snapshots", async ({ page }, testInfo) => {
    async function capture(name: string) {
      const dir = process.env.NP_LAB_CAPTURE;
      if (dir && testInfo.project.name === "chromium") await page.screenshot({ path: path.join(dir, name + ".png") });
    }
    await page.setViewportSize({ width: 1366, height: 768 });
    await fixture(page, "scry");
    await expect(page.getByTestId("decision-panel")).toBeVisible();
    await capture("private-piles");
    await fixture(page, "dice");
    await page.getByLabel("Motion").selectOption("Reduced");
    await page.locator(".outcome-tray summary").press("Enter");
    await capture("effective-dice");
    await page.setViewportSize({ width: 1920, height: 1080 });
    await fixture(page, "vote");
    await phase(page, "Completed");
    await page.locator(".outcome-tray summary").press("Enter");
    await capture("public-tally");
    await page.setViewportSize({ width: 1024, height: 520 });
    await phase(page, "Overflow");
    await fixture(page, "targets");
    const last = page.getByTestId("choice-target-A81");
    await last.press("Space");
    await expect(last).toBeChecked();
    await expect(last).toBeInViewport();
    await capture("target-overflow");
    await page.getByTestId("submit-choice").press("Enter");
    await expect(page.locator("pre")).toContainText("A81");
  });
});

test("@interaction-lab search the catalogue and open only a related family example", async ({ page }, info) => {
  await page.setViewportSize({ width: 390, height: 700 });
  await page.goto(route);
  const open = page.getByRole("button", { name: "Catalogue", exact: true });
  await open.press("Enter");
  const catalogue = page.getByRole("dialog", { name: "Interaction catalogue" });
  const search = catalogue.getByRole("searchbox");
  await search.fill("p2_b2_41_lunar_hatchling_basic_landcycling");
  await catalogue.locator("summary").first().press("Enter");
  await expect(catalogue.locator("small").filter({ hasText: /^Contract review$/ })).toBeVisible();
  await expect(catalogue.getByText(/With an eligible basic land/)).toBeVisible();
  await expect(catalogue.getByRole("button", { name: /Open example/ })).toHaveCount(0);
  await search.fill("does not match a reviewed operation");
  await expect(catalogue.getByRole("status")).toHaveText("No matches");
  await search.fill("secret number extremes");
  await catalogue.locator("summary").first().press("Enter");
  await expect(catalogue).toContainText("secret_number_extremes");
  await expect(catalogue).toContainText("F24");
  await expect(catalogue.getByText(/Only the issued nonnegative decimal/)).toBeVisible();
  await expect(catalogue.getByText("Family evidence", { exact: false }).first()).toBeVisible();
  expect(await catalogue.evaluate(el => el.scrollWidth <= el.clientWidth)).toBe(true);
  if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium")
    await page.screenshot({ path: path.join(process.env.NP_LAB_CAPTURE, "catalogue-mobile.png") });
  await catalogue.getByRole("button", { name: "Open example · Secret numbers" }).press("Enter");
  await expect(catalogue).toBeHidden();
  await expect(page.getByTestId("choice-number")).toBeVisible();
  await expect(open).toBeFocused();
});
