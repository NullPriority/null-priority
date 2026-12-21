import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

async function measure(page: Page) {
  return page.locator(".adaptive-decision-surface").evaluate(surface => {
    const fields = surface.querySelector<HTMLElement>(".contextual-fields")!;
    const bounds = surface.getBoundingClientRect();
    const footer = surface.querySelector("footer")!.getBoundingClientRect();
    return {
      width: bounds.width, height: bounds.height, overflow: fields.scrollHeight - fields.clientHeight,
      horizontal: Math.max(fields.scrollWidth - fields.clientWidth, surface.scrollWidth - surface.clientWidth),
      contained: footer.bottom <= Math.min(bounds.bottom, innerHeight) + 1 && footer.top >= 0,
    };
  });
}

test.describe("@interaction-lab adaptive decision sizing", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto("/tabletop-showcase?showcase=1&lab=1");
  });

  test("compact decisions expand for wrapped targets and shrink when more rows fit", async ({ page }, info) => {
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.getByLabel("Fixture").selectOption("number");
    const scalar = await measure(page);
    expect(scalar.width).toBeLessThan(400);
    expect(scalar.overflow).toBeLessThanOrEqual(1);
    await page.getByLabel("Fixture").selectOption("targets");
    const few = await measure(page);
    expect(few.width).toBeLessThan(500);
    expect(few.overflow).toBeLessThanOrEqual(1);
    await page.getByLabel("Lifecycle").selectOption("Overflow");
    const many = await measure(page);
    expect(many.width).toBeGreaterThan(few.width * 1.4);
    expect(many.horizontal).toBeLessThanOrEqual(1);
    expect(many.contained).toBeTruthy();
    const target = page.getByTestId("choice-target-A17");
    await target.press("Space");
    await page.setViewportSize({ width: 1920, height: 1080 });
    await expect.poll(async () => (await measure(page)).overflow).toBeLessThanOrEqual(1);
    const tall = await measure(page);
    expect(tall.width).toBeLessThan(1100);
    expect(tall.contained).toBeTruthy();
    await expect(target).toBeChecked();
    await expect(target).toBeFocused();
    await info.attach("adaptive bounds", { body: JSON.stringify({ scalar, few, many, tall }), contentType: "application/json" });
    if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
      await page.screenshot({ path: path.join(process.env.NP_LAB_CAPTURE, "adaptive-targets.png") });
    }
  });

  test("Home and End move focus across mobile targets without changing the draft", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 700 });
    await page.getByLabel("Lifecycle").selectOption("Overflow");
    await page.getByRole("combobox", { name: "Items" }).selectOption("500");
    const first = page.getByTestId("choice-target-A17");
    const last = page.getByTestId("choice-target-A516");
    await first.press("Space");
    await page.keyboard.press("End");
    await expect(last).toBeFocused();
    await expect(last).toBeInViewport({ ratio: 1 });
    await expect(last).not.toBeChecked();
    await page.keyboard.press("Home");
    await expect(first).toBeFocused();
    await expect(first).toBeInViewport({ ratio: 1 });
    await expect(first).toBeChecked();
    expect((await measure(page)).horizontal).toBeLessThanOrEqual(1);
  });

  test("short and narrow views keep actions reachable while scrolling to the final option", async ({ page }, info) => {
    await page.getByLabel("Lifecycle").selectOption("Overflow");
    for (const [width, height] of [[1024, 520], [390, 700]]) {
      await page.setViewportSize({ width, height });
      const last = page.getByTestId("choice-target-A81");
      await last.press("Space");
      await expect(last).toBeInViewport();
      await expect(page.getByTestId("submit-choice")).toBeInViewport({ ratio: 1 });
      const bounds = await measure(page);
      expect(bounds.overflow).toBeGreaterThan(0);
      expect(bounds.horizontal).toBeLessThanOrEqual(1);
      expect(bounds.contained).toBeTruthy();
      if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
        await page.screenshot({ path: path.join(process.env.NP_LAB_CAPTURE, "adaptive-" + width + ".png") });
      }
      await last.press("Space");
    }
  });
});
