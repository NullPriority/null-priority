import { expect, test } from "@playwright/test";
import path from "node:path";

test("recent activity filters authorized events and preserves reduced-motion outcome text", async ({ page }, info) => {
  const artPath = process.env.QUORUNE_COMBAT_ART_FIXTURES;
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route(/\/api\/v1\/cards\/30997b43\/image\?/, (route) => artPath
    ? route.fulfill({ path: path.join(artPath, "30997b43.jpg"), contentType: "image/jpeg" })
    : route.fulfill({ body: '<svg xmlns="http://www.w3.org/2000/svg" width="200" height="280"/>', contentType: "image/svg+xml" }));
  await page.addInitScript(() => {
    const animate = Element.prototype.animate;
    Element.prototype.animate = function (...args) {
      const animation = animate.apply(this, args);
      queueMicrotask(() => {
        if (animation.id === "table-motion:elimination") document.body.dataset.outcomeMotion = "played";
      });
      return animation;
    };
  });

  async function open() {
    await page.goto("/");
    await page.evaluate(async () => {
      const support = "/tests/support/recorded-activity-surface.tsx";
      (await import(support)).mountRecordedActivitySurface();
    });
    await expect(page.getByTestId("player-B")).toBeVisible();
  }
  await open();
  const activity = page.getByRole("list", { name: "Recent activity" });
  const filters = page.getByRole("group", { name: "Filter recent activity" });
  const turn = filters.getByRole("combobox", { name: "Turn" });
  const seat = filters.getByRole("combobox", { name: "Seat" });
  const action = filters.getByRole("combobox", { name: "Action" });
  await expect(activity).toContainText("Turn 3 began (extra turn).");
  if (artPath) await expect.poll(() => page.locator('[data-card-ref="B19"] img').first()
    .evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(100);
  await turn.selectOption("7");
  await seat.selectOption("B");
  await action.selectOption("movement");
  await expect(activity.getByRole("listitem")).toHaveCount(1);
  await expect(activity.getByRole("button", { name: "Raging Goblin" })).toBeVisible();
  await expect(activity).toContainText("moved from the battlefield to the graveyard");
  await expect(activity).not.toContainText("PRIVATE-ZONE-MARKER");
  await page.screenshot({ path: info.outputPath("recorded-activity.png") });
  await action.selectOption("combat");
  await expect(activity.getByRole("listitem")).toHaveCount(1);
  await expect(activity).toContainText("Declared 1 blocker.");
  await action.selectOption("mana");
  await expect(activity).toContainText("2 red mana");
  await turn.selectOption("6");
  await expect(activity).toContainText("No recent activity matches these filters.");
  await seat.selectOption("C");
  await action.selectOption("movement");
  await expect(activity).toContainText("Drew 1 card.");

  const outcome = page.locator(".table-move-notice").getByText("Seat B lost the game after reaching 0 life.");
  await page.getByRole("button", { name: "Apply public outcome" }).click();
  await expect(page.getByTestId("player-B")).toHaveCount(0);
  await expect(outcome).toBeVisible();
  await expect(page.locator("body")).toHaveAttribute("data-outcome-motion", "played");

  await page.emulateMedia({ reducedMotion: "reduce" });
  await open();
  await page.getByRole("button", { name: "Apply public outcome" }).click();
  await expect(outcome).toBeVisible();
  await expect(page.locator("body")).not.toHaveAttribute("data-outcome-motion", "played");
});
