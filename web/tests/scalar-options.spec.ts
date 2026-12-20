import { expect, test } from "@playwright/test";
import path from "node:path";

test.describe("@interaction-lab scalar options", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto("/tabletop-showcase?showcase=1&lab=1");
    await page.getByLabel("Fixture").selectOption("options");
  });

  test("small native lists preserve an issued number, even beside the same digits as text", async ({ page }) => {
    const picker = page.getByTestId("choice-option");
    await expect(picker.locator("option")).toHaveCount(3);
    await picker.selectOption({ label: "Two charges" });
    await expect(page.locator("pre")).toHaveCount(0);
    await page.getByTestId("submit-choice").press("Enter");
    expect(JSON.parse(await page.locator("pre").innerText()).choices).toEqual({ option: 2 });
  });

  test("huge lists page and filter locally, with no command on Enter", async ({ page }, info) => {
    await page.setViewportSize({ width: 1024, height: 520 });
    await page.getByLabel("Lifecycle").selectOption("Overflow");
    const picker = page.getByTestId("choice-option");
    await picker.focus();
    await expect(page.getByRole("listbox").getByRole("option")).toHaveCount(8);
    await picker.press("PageDown");
    await expect(page.getByRole("listbox").getByRole("option").first()).toContainText("Rune 9");
    await picker.fill("missing");
    await picker.press("Enter");
    await expect(page.getByText("No matching options")).toBeVisible();
    await picker.fill("Rune 1024");
    await expect(page.getByRole("listbox").getByRole("option")).toHaveCount(1);
    if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
      await page.screenshot({ path: path.join(process.env.NP_LAB_CAPTURE, "scalar-search.png") });
    }
    await picker.press("Enter");
    await expect(page.locator("pre")).toHaveCount(0);
    await expect(picker).toHaveAttribute("aria-expanded", "false");
    await page.getByTestId("submit-choice").press("Enter");
    expect(JSON.parse(await page.locator("pre").innerText()).choices).toEqual({ option: "rune:1024" });
  });
});
