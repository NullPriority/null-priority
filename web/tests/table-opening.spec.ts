import { expect, test, type Page } from "@playwright/test";
import { duel } from "./support/campaignDuel";

const print = {
  contentType: "image/svg+xml",
  body: '<svg xmlns="http://www.w3.org/2000/svg" width="244" height="340"><rect width="244" height="340" fill="#368677"/></svg>',
};

function barrier() {
  let release!: () => void;
  const held = new Promise<void>(resolve => { release = resolve; });
  return { held, release };
}

async function covered(page: Page) {
  await expect(page.locator("[data-table-opening]")).toBeVisible();
  await expect(page.locator("[data-table-opening]")).not.toContainText(/\d+ of \d+ cards/i);
  await expect(page.locator(".game-shell")).toHaveAttribute("inert", "");
  await expect(page.getByTestId("action-keep")).toBeHidden();
  await expect(page.getByTestId("meridian-field")).toBeHidden();
  await expect(page.getByTestId("tabletop-hand")).toBeHidden();
}

test("Campaign waits for the rendered map and actual opening hand decode before enabling play", async ({ page }) => {
  const terrain = barrier();
  await page.route("**/environment.worker.ts*", async route => { await terrain.held; await route.continue(); });
  const prints: string[] = [];
  await page.route("**/api/v1/cards/**", route => {
    prints.push(route.request().url());
    return route.fulfill(print);
  });
  await page.addInitScript(() => {
    const original = HTMLImageElement.prototype.decode;
    const held = new Promise<void>(resolve => window.addEventListener("finish-hand", () => resolve(), { once: true }));
    HTMLImageElement.prototype.decode = async function () {
      await original.call(this);
      if (this.closest("[data-hand-print]")) await held;
    };
  });
  const table = await duel(page, "campaign", { environment: "grove" });
  const field = page.getByTestId("meridian-field");
  const canvas = field.locator("[data-field-paint] canvas");
  await expect(canvas).toHaveAttribute("data-grain", "base");
  await expect(page.locator("[data-hand-print] img")).toHaveCount(7);
  await covered(page);
  if (process.env.MTG_TABLETOP_EVIDENCE_DIR) {
    await page.screenshot({ path: process.env.MTG_TABLETOP_EVIDENCE_DIR + "/duel-loading.png" });
  }
  terrain.release();
  await expect(canvas).toHaveAttribute("data-grain", "full");
  await expect(field).toHaveAttribute("data-field-renderer", "webgl");
  await expect(page.locator("[data-table-opening]")).toContainText("Building cache…");
  await covered(page);
  await page.evaluate(() => window.dispatchEvent(new Event("finish-hand")));
  await expect(page.getByTestId("action-keep")).toBeVisible();
  await expect(page.locator("[data-table-opening]")).toHaveCount(0);
  expect(prints.some(url => url.includes("preview_width=976"))).toBe(true);
  await table.publish(false, false, true);
  await expect(field).toBeVisible();
  await expect(page.locator("[data-table-opening]")).toHaveCount(0);
});

test("Flat campaign waits for a commander and recovers unreadable hand art with projected text", async ({ page }) => {
  const commander = barrier();
  let retries = 0;
  await page.route("**/api/v1/cards/**", async route => {
    const url = route.request().url();
    if (url.includes("/3364bad6")) await commander.held;
    if (url.includes("/a3fb7228")) {
      if (url.includes("size=normal")) retries++;
      return route.fulfill({ status: 404 });
    }
    return route.fulfill(print);
  });
  await duel(page, "campaign", { scene: false });
  await expect(page.locator("[data-table-opening]")).toContainText("Hand ready");
  await covered(page);
  commander.release();
  await expect(page.getByTestId("action-keep")).toBeVisible();
  expect(retries).toBeGreaterThanOrEqual(2);
  const fallback = page.locator("[data-hand-print]").first();
  await expect(fallback).toContainText("Basic Land");
  await expect(fallback).toContainText("Add");
  await expect(fallback.locator('[aria-label="red mana"]').first()).toBeVisible();
  if (process.env.MTG_TABLETOP_EVIDENCE_DIR) {
    await page.screenshot({ path: process.env.MTG_TABLETOP_EVIDENCE_DIR + "/duel-fallback.png" });
  }
});

test("A stalled image allows an explicit early start and never covers later decisions", async ({ page }) => {
  const stall = barrier();
  await page.route("**/api/v1/cards/**", async route => {
    if (route.request().url().includes("/a3fb7228")) await stall.held;
    return route.fulfill(print);
  });
  await duel(page, "campaign", { scene: false });
  const continueButton = page.getByRole("button", { name: "Play while artwork loads" });
  await expect(continueButton).toBeVisible();
  await covered(page);
  await continueButton.click();
  await expect(page.getByTestId("action-keep")).toBeVisible();
  stall.release();
  await expect(page.locator("[data-hand-print] img")).toHaveCount(7);
  await expect(page.locator("[data-table-opening]")).toHaveCount(0);
});

test("A failed terrain worker and missing large prints use the base map and normal cards", async ({ page }) => {
  await page.route("**/environment.worker.ts*", route => route.abort());
  await page.route("**/api/v1/cards/**", route =>
    route.fulfill(route.request().url().includes("preview_width=976") ? { status: 404 } : print));
  await duel(page, "campaign", { environment: "grove" });
  await expect(page.getByTestId("action-keep")).toBeVisible({ timeout: 25000 });
  await expect(page.getByTestId("meridian-field")).toHaveAttribute("data-field-renderer", "webgl");
  await expect(page.locator("[data-field-paint] canvas")).toHaveAttribute("data-grain", "base");
  await expect(page.locator('[data-hand-print] img[src*="size=normal"]')).toHaveCount(7);
});

test("A terminal projection retires an unfinished opening", async ({ page }) => {
  const stall = barrier();
  await page.route("**/api/v1/cards/**", async route => {
    if (route.request().url().includes("/a3fb7228")) await stall.held;
    return route.fulfill(print);
  });
  const table = await duel(page, "campaign", { scene: false });
  await expect(page.locator("[data-hand-print] img")).toHaveCount(7);
  await covered(page);
  await table.publish(true);
  await expect(page.getByTestId("game-over-banner")).toBeVisible();
  stall.release();
  await expect(page.locator("[data-table-opening]")).toHaveCount(0);
});

test("Ordinary duel holds the visible commander until decode and ignores play shortcuts", async ({ page }) => {
  const commands: string[] = [];
  page.on("request", request => {
    if (request.url().endsWith("/commands")) commands.push(request.method());
  });
  await page.route("**/api/v1/cards/**", route => route.fulfill(print));
  await page.addInitScript(() => {
    const decode = HTMLImageElement.prototype.decode;
    const held = new Promise<void>(resolve => window.addEventListener("commander-ready", () => resolve(), { once: true }));
    HTMLImageElement.prototype.decode = async function () {
      await decode.call(this);
      if (this.closest("[data-zone-offer='cmd']")) await held;
    };
  });
  await duel(page, "ordinary", { scene: false });
  const cover = page.locator("[data-table-opening]");
  await expect(cover).toContainText("Battlefield ready");
  await expect(cover).toContainText("Hand ready");
  await expect(cover).toContainText("Loading commander");
  await page.keyboard.press("Space");
  await page.keyboard.press("Enter");
  await covered(page);
  if (process.env.MTG_TABLETOP_EVIDENCE_DIR) {
    await page.screenshot({ path: process.env.MTG_TABLETOP_EVIDENCE_DIR + "/ordinary-commander.png" });
  }
  await page.evaluate(() => window.dispatchEvent(new Event("commander-ready")));
  await expect(page.getByTestId("action-keep")).toBeEnabled();
  await expect(page.locator("[data-zone-offer='cmd'] img")).toBeVisible();
  expect(commands).toEqual([]);
});

test("A stuck opening eventually releases with readable fallback controls", async ({ page }) => {
  const stall = barrier();
  await page.clock.install();
  await page.route("**/api/v1/cards/**", async route => {
    if (route.request().url().includes("/a3fb7228")) await stall.held;
    return route.fulfill(print);
  });
  await duel(page, "ordinary", { scene: false });
  await expect(page.locator("[data-hand-print] img")).toHaveCount(7);
  await covered(page);
  await page.clock.fastForward(31_000);
  await expect(page.getByTestId("action-keep")).toBeVisible();
  await expect(page.locator("[data-hand-print]").first()).toContainText("Mountain");
  stall.release();
});
