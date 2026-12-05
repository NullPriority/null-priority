import { expect, test, type Page } from "@playwright/test";

async function geometry(page: Page) {
  return page.evaluate(() => {
    const metrics = (selector: string) => {
      const node = document.querySelector<HTMLElement>(selector)!;
      const bounds = node.getBoundingClientRect();
      return { width: bounds.width, height: bounds.height, left: bounds.left, right: bounds.right,
        top: bounds.top, bottom: bounds.bottom };
    };
    const dock = metrics(".table-bottom-dock");
    const hand = metrics(".hand-panel");
    const decision = metrics(".decision-dock");
    const controls = metrics(".turn-yield-dock");
    const toolbar = metrics(".table-dock-toolbar");
    const value = getComputedStyle(document.querySelector(".table-bottom-dock")!).getPropertyValue("--table-hand-occupied-width");
    return { viewport: [innerWidth, innerHeight], dock, hand, decision, controls, toolbar, occupied: Number.parseFloat(value) };
  });
}

async function settledGeometry(page: Page) {
  await page.evaluate(async () => {
    for (let frame = 0; frame < 3; frame++) await new Promise(requestAnimationFrame);
  });
  return geometry(page);
}

for (const viewport of [{ width: 1440, height: 850 }, { width: 1366, height: 525 }, { width: 390, height: 680 }]) {
  test(`measured hand and stable decision bounds at ${viewport.width} × ${viewport.height}`, async ({ page }, info) => {
    await page.setViewportSize(viewport);
    await page.route("**/api/v1/cards/**", (route) => route.abort());
    await page.goto("/");
    await page.evaluate(async () => {
      const path = "/tests/support/hand-occupancy.tsx";
      const fixture = await import(/* @vite-ignore */ path);
      fixture.mountHandOccupancy();
    });
    const controls = page.getByTestId("turn-yield-dock");
    const confirm = page.getByRole("button", { name: "Confirm choice" });
    const samples: Record<string, Awaited<ReturnType<typeof geometry>>> = {};
    async function record(name: string) {
      await expect.poll(async () => (await geometry(page)).occupied).toBeGreaterThan(0);
      await expect(confirm).toBeInViewport({ ratio: 1 });
      await expect(controls.getByText("Loop shortcut", { exact: true })).toBeInViewport({ ratio: 1 });
      await expect(controls.getByText("Priority stops", { exact: true })).toBeInViewport({ ratio: 1 });
      await expect(controls.getByRole("button", { name: "Pass turn" })).toBeInViewport({ ratio: 1 });
      const measured = await settledGeometry(page);
      expect(measured.hand.right).toBeLessThanOrEqual(measured.decision.left + 1);
      expect(measured.toolbar.bottom).toBeLessThanOrEqual(measured.decision.top + 1);
      expect(measured.decision.bottom).toBeLessThanOrEqual(viewport.height + 1);
      expect(measured.controls.bottom).toBeLessThanOrEqual(measured.toolbar.bottom + 1);
      expect(measured.toolbar.width).toBeCloseTo(viewport.width > 700 ? measured.decision.width : measured.dock.width, 0);
      expect(measured.decision.right).toBeLessThanOrEqual(viewport.width + 1);
      samples[name] = measured;
      return measured;
    }
    const short = await record("short-hand-visible-rail");
    await page.getByRole("button", { name: "Full hand" }).click();
    await expect.poll(async () => (await geometry(page)).occupied).toBeGreaterThan(short.occupied + 50);
    const full = await record("full-hand-visible-rail");
    if (viewport.width > 700) {
      expect(short.hand.width).toBeLessThan(full.hand.width);
      expect(short.decision.width).toBeGreaterThan(full.decision.width + 65);
    }
    await page.getByRole("button", { name: "Hide rail" }).click();
    await expect(page.getByRole("complementary", { name: "Table rail" })).toHaveCount(0);
    await record("full-hand-hidden-rail");
    await page.getByRole("button", { name: "Short hand" }).click();
    await expect.poll(async () => (await geometry(page)).occupied).toBeLessThan(full.occupied);
    await record("short-hand-hidden-rail");
    await page.getByRole("button", { name: "Show rail" }).click();
    const popup = page.waitForEvent("popup");
    await page.getByRole("button", { name: "Pop out viewer" }).click();
    const viewer = await popup;
    try {
      await expect(page.getByRole("complementary", { name: "Table rail" })).toHaveCount(0);
      const popped = await record("short-hand-popped-viewer");
      await page.getByRole("button", { name: "Toggle out-of-flow form" }).click();
      await expect(confirm).toHaveCount(0);
      const floating = await settledGeometry(page);
      expect(floating.decision).toEqual(popped.decision);
      await page.getByRole("button", { name: "Toggle out-of-flow form" }).click();
      await confirm.click();
      await expect(page.locator("body")).toHaveAttribute("data-confirmed", "true");
      await controls.getByText("Loop shortcut", { exact: true }).click();
      await expect(controls.getByText("Repeat an exact action")).toBeVisible();
      await controls.getByText("Loop shortcut", { exact: true }).click();
      await controls.getByText("Priority stops", { exact: true }).click();
      await expect(controls.getByText("Set stops")).toBeVisible();
    } finally {
      await viewer.close();
    }
    await info.attach("dock-geometry", { body: JSON.stringify(samples), contentType: "application/json" });
  });
}
