import { expect, test, type Page } from "@playwright/test";
import { duel } from "./support/campaignDuel";
import { openGameMenu } from "./support/startup";
import type { CampaignSave, Catalog } from "../src/campaign/types";

async function capture(page: Page, name: string) {
  const root = process.env.MTG_TABLETOP_EVIDENCE_DIR;
  if (root) await page.screenshot({ path: root + "/" + name + ".png", animations: "disabled" });
}

async function opening(page: Page) {
  const faces = page.locator("[data-campaign-opening] [data-fan-face]");
  await expect(faces).toHaveCount(7);
  await expect(page.getByTestId("action-keep")).toBeVisible();
  await expect(page.locator("[data-table-opening]")).toHaveCount(0);
  await expect(faces.first()).toBeVisible();
  await expect(faces.last()).toBeVisible();
  await expect.poll(() => faces.evaluateAll(items => items.every(el => {
    const rect = el.getBoundingClientRect();
    return rect.height > 85 && rect.bottom <= innerHeight + 1 && rect.top > 0;
  }))).toBe(true);
  await expect(page.getByTestId("action-keep")).toBeInViewport();
  await expect(page.getByTestId("action-mulligan")).toBeInViewport();
}

test("Live campaign duel shows the committed mission and returns after surrender", async ({ page }) => {
  test.skip(process.env.MTG_CAMPAIGN_LIVE !== "1", "Requires the pinned card database");
  test.setTimeout(280_000);
  await page.setViewportSize({ width: 1536, height: 1050 });
  await page.goto("/tabletop#/campaign");
  await page.getByLabel("Guest name").fill("River", { timeout: 60_000 });
  await page.getByRole("button", { name: "Torbran, Thane of Red Fell", exact: true }).click();
  await page.getByRole("button", { name: "Begin campaign" }).click();
  await page.getByRole("button", { name: /Review duel · Defend/ }).first().click({ timeout: 45_000 });
  const dialog = page.getByRole("dialog");
  await capture(page, "campaign-live-before-duel");
  const started = Date.now();
  await dialog.getByRole("button", { name: "Start duel" }).click();
  await expect(page.getByTestId("action-keep")).toBeVisible({ timeout: 150_000 });
  if (process.env.MTG_TABLETOP_EVIDENCE_DIR) {
    const ready = await page.locator("[data-hand-print]").evaluateAll(cards => cards.filter(card => {
      const print = card.querySelector("img");
      return print && print.complete && print.naturalWidth > 0;
    }).length);
    console.info("Duel ready in", Date.now() - started, "ms with", ready, "opening prints");
  }
  await capture(page, "campaign-live-first-frame");
  const [save, catalog]: [CampaignSave, Catalog] = await Promise.all([
    page.request.get("/api/v1/campaign").then(r => r.json()),
    page.request.get("/api/v1/campaign/catalog").then(r => r.json()),
  ]);
  const match = save.state!.active!;
  const enemy = catalog.cards[catalog.enemies[match.enemy].commander].name;
  await expect(page.getByTestId("campaign-duel-objective")).toHaveText(match.title);
  await expect(page.getByTestId("player-B")).toContainText(enemy);
  await expect(page.getByTestId("player-A")).toContainText("Torbran");
  await opening(page);
  await expect(page.locator("[data-opening-draws='7']")).toHaveCount(2);
  await page.getByTestId("activity-panel").getByRole("button", { name: "Full screen" }).click();
  const log = page.getByTestId("public-game-log");
  await expect(log.getByTestId("public-log-entry").filter({ hasText: /drew 1 card\./i })).toHaveCount(14);
  await log.getByRole("button", { name: "Back to table" }).click();
  await capture(page, "campaign-live-opening");
  const rail = page.locator("[data-meridian-rail]");
  const before = (await rail.boundingBox())!;
  await page.getByTestId("action-keep").click();
  await expect(page.locator("[data-campaign-opening]")).toHaveCount(0);
  await openGameMenu(page);
  await page.getByTestId("action-concede").click();
  await page.getByTestId("choice-dialog").getByTestId("submit-choice").click();
  const result = page.getByTestId("game-over-banner");
  await expect(result).toContainText("Defeat");
  await expect(result).toContainText(match.title);
  await expect(result).toContainText("You conceded");
  await expect(page.getByTestId("watch-mode")).toHaveCount(0);
  await expect.poll(async () => (await rail.boundingBox())!.x).toBeCloseTo(before.x, 0);
  await expect.poll(async () => (await rail.boundingBox())!.y).toBeCloseTo(before.y, 0);
  await capture(page, "campaign-live-surrender");
  await result.getByRole("button", { name: "Return to campaign" }).click();
  await expect(page.getByRole("navigation", { name: "Campaign" })).toBeVisible();
  await expect(page.getByTestId("game-over-banner")).toHaveCount(0);
});

test("Campaign duel keeps the rail, explains the public loss and retires an expired action", async ({ page }) => {
  await page.setViewportSize({ width: 1536, height: 1050 });
  const table = await duel(page);
  await expect(page.getByTestId("campaign-duel-objective")).toHaveText(table.title);
  await expect(page.getByTestId("player-A")).toContainText("Juri");
  await expect(page.getByTestId("player-B")).toContainText("Goreclaw");
  await opening(page);
  await expect(page.locator("[data-opening-draws='7']")).toHaveCount(2);
  await capture(page, "campaign-opening");
  const rail = page.locator("[data-meridian-rail]");
  const left = (await rail.boundingBox())!.x;
  await page.getByTestId("action-keep").click();
  await expect(page.locator(".toast")).toContainText("That action expired");
  await table.publish(false, false, true);
  await expect(page.locator('[data-scene-key][data-card-ref="A8"]')).toHaveCount(1);
  await table.publish(true);
  const end = page.getByTestId("game-over-banner");
  await expect(page.locator(".toast")).toHaveCount(0);
  await expect(end).toContainText("Victory");
  await expect(end).toContainText(table.title);
  await expect(end).toContainText("Goreclaw lost the game after reaching -2 life.");
  await expect(end).not.toContainText("1 damage");
  await expect(end).not.toContainText("private evidence");
  await expect(rail.getByTestId("activity-panel")).not.toContainText("A won the game.");
  await expect(end.getByRole("button", { name: "Return to campaign" })).toBeVisible();
  expect((await rail.boundingBox())!.x).toBeCloseTo(left, 0);
  await capture(page, "campaign-victory");
  await end.getByRole("button", { name: "View final table" }).click();
  await expect(page.locator("[data-meridian-final]")).toBeVisible();
  await end.getByRole("button", { name: "Show result" }).click();
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(end.getByRole("button", { name: "Return to campaign" })).toBeInViewport({ ratio: 1 });
  await capture(page, "campaign-victory-mobile");
  expect(table.requests.every(item => item.startsWith("GET "))).toBe(true);
});

test("Campaign draw on a phone is never described as winning a defense", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const table = await duel(page);
  await expect(page.getByTestId("campaign-duel-objective")).toBeVisible();
  await expect(page.getByTestId("player-B").locator("[data-seat-target='B'] strong")).toHaveText("Goreclaw");
  await opening(page);
  await capture(page, "campaign-opening-mobile");
  await table.publish(true, true);
  const end = page.getByTestId("game-over-banner");
  await expect(end).toContainText("Draw");
  await expect(end).not.toContainText("lost the game");
  await expect(end).not.toContainText("Victory");
});

test("A different game in the active save cannot label the current duel", async ({ page }) => {
  const table = await duel(page, "unrelated");
  await expect.poll(() => table.requests.includes("GET /campaign")).toBe(true);
  await table.publish(true);
  await expect(page.getByTestId("game-over-banner")).toContainText("You win!");
  await expect(page.getByTestId("campaign-duel-objective")).toHaveCount(0);
  await expect(page.getByTestId("campaign-matchup")).toHaveCount(0);
  expect(table.requests).not.toContain("GET /campaign/catalog");
});

test("A resumed campaign duel keeps the saved commander and faction from its own edition", async ({ page }) => {
  const table = await duel(page, "legacy");
  await expect(page.getByTestId("campaign-duel-objective")).toHaveText(table.title);
  await expect(page.getByTestId("player-B")).toContainText("Goreclaw");
  await table.publish(true);
  await expect(page.getByTestId("campaign-matchup")).toContainText("The Long Caravan");
  await expect(page.getByTestId("campaign-matchup")).not.toContainText("New rival");
});

test("Ordinary tables skip campaign reads and keep relevant command errors", async ({ page }) => {
  const table = await duel(page, "ordinary");
  await expect(page.locator("[data-campaign-opening]")).toHaveCount(0);
  await page.getByTestId("action-keep").click();
  await expect(page.locator(".toast")).toContainText("A relevant command error.");
  await table.publish(true);
  await expect(page.locator(".toast")).toContainText("A relevant command error.");
  await expect(page.getByTestId("game-over-banner")).toContainText("You win!");
  expect(table.requests).toEqual([]);
});

test("The root entry keeps the campaign objective and exit", async ({ page }) => {
  const table = await duel(page, "campaign", {}, "/");
  await expect(page.getByTestId("campaign-duel-objective")).toHaveText(table.title);
  await expect(page.getByTestId("player-B")).toContainText("Goreclaw");
  await table.publish(true);
  const end = page.getByTestId("game-over-banner");
  await expect(end).toContainText(table.title);
  await expect(end).toContainText("Victory");
  await expect(end.getByRole("button", { name: "Return to campaign" })).toBeVisible();
});

test("A campaign siege identifies the boss and assisted attempt without inventing rewards", async ({ page }) => {
  const table = await duel(page, "boss");
  const objective = page.getByTestId("campaign-duel-objective");
  await expect(objective).toHaveText("The Ashen Court · The final assault · Assisted");
  await expect(page.getByTestId("player-B")).toContainText("Ayara");
  await table.publish(true);
  const end = page.getByTestId("game-over-banner");
  await expect(end).toContainText("The final assault · Assisted");
  await expect(end).not.toContainText(/gold|packs|reward/i);
  await capture(page, "campaign-boss");
});
