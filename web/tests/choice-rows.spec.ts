import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

async function open(page: Page, fixture: string) {
  await page.goto("/tabletop-showcase?showcase=1&lab=1");
  await page.getByLabel("Fixture").selectOption(fixture);
  await page.getByLabel("Lifecycle").selectOption("Overflow");
  const rows = page.getByRole("combobox", { name: "Visible rows" });
  await expect(rows).toHaveValue("0");
  await page.getByRole("button", { name: "Next rows" }).press("Enter");
  await expect(rows).toHaveValue("1");
  await page.getByRole("button", { name: "Previous rows" }).press("Enter");
  await expect(rows).toHaveValue("0");
  return rows;
}

async function confirm(page: Page) {
  const submit = page.getByTestId("submit-choice");
  await expect(submit).toBeInViewport();
  await expect(page.locator("pre")).toHaveCount(0);
  await submit.press("Enter");
  return JSON.parse(await page.locator("pre").innerText()).choices;
}

test.describe("@interaction-lab dense decisions", () => {
  test("object map enforces minimum across pages and preserves first and last identities", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 700 });
    const rows = await open(page, "objects");
    await expect(page.locator(".choice-row-grid select")).toHaveCount(8);
    await page.getByTestId("choice-choices-A17").selectOption("keep");
    await page.getByTestId("submit-choice").press("Enter");
    await expect(page.getByRole("alert")).toContainText("requires 2");
    await rows.selectOption("8");
    await page.getByTestId("choice-choices-A81").selectOption("sacrifice");
    await expect(page.getByRole("status")).toContainText("2 of 65 assigned");
    expect(await confirm(page)).toEqual({ choices: { A17: "keep", A81: "sacrifice" } });
  });

  test("assignment map excludes helpers already used on another page", async ({ page }) => {
    const rows = await open(page, "assignments");
    await page.getByTestId("choice-helpers-A17").selectOption("B1");
    await rows.selectOption("8");
    const last = page.getByTestId("choice-helpers-A81");
    await expect(last.locator('option[value="B1"]')).toHaveJSProperty("disabled", true);
    await last.selectOption("B2");
    expect(await confirm(page)).toEqual({ helpers: { A17: "B1", A81: "B2" } });
  });

  test("quantity map keeps its exact total across pages and short layouts", async ({ page }, info) => {
    await page.setViewportSize({ width: 1024, height: 520 });
    const rows = await open(page, "quantities");
    await page.getByTestId("choice-counters-A17").fill("2");
    await expect(page.getByRole("status")).toContainText("1 remaining");
    if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
      await page.screenshot({ path: path.join(process.env.NP_LAB_CAPTURE, "quantity-pages.png") });
    }
    await rows.selectOption("8");
    await page.getByTestId("choice-counters-A81").fill("1");
    await expect(page.getByRole("status")).toContainText("0 remaining");
    expect(await confirm(page)).toEqual({ counters: { A17: 2, A81: 1 } });
  });

  test("multi-target copy keeps both selected targets at capacity", async ({ page }) => {
    await page.goto("/tabletop-showcase?showcase=1&lab=1");
    await page.getByLabel("Fixture").selectOption("retarget");
    const slot = (ref: string) => page.getByTestId("choice-copy-0-target-" + ref);
    await slot("A17").check();
    await slot("A18").check();
    await expect(slot("A19")).toBeDisabled();
    await slot("A17").uncheck();
    await slot("A19").check();
    expect(await confirm(page)).toEqual({ copy_targets: [{ target: ["A18", "A19"] }] });
  });

  test("paged copies preserve original target slots and absolute copy order", async ({ page }, info) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    const rows = await open(page, "copies");
    await expect(page.locator(".choice-row-grid select")).toHaveCount(16);
    await page.getByTestId("choice-copy-0-slot-1").selectOption("A19");
    if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
      await page.screenshot({ path: path.join(process.env.NP_LAB_CAPTURE, "copy-pages.png") });
    }
    await rows.selectOption("8");
    await page.getByTestId("choice-copy-64-slot-0").selectOption("A19");
    const { copy_targets } = await confirm(page);
    expect(copy_targets).toHaveLength(65);
    expect(copy_targets[0]).toEqual([{ retain: 0 }, { group: "target", ref: "A19" }]);
    expect(copy_targets[63]).toEqual([{ retain: 0 }, { retain: 1 }]);
    expect(copy_targets[64]).toEqual([{ group: "target", ref: "A19" }, { retain: 1 }]);
  });
});
