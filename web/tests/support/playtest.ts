import { errors, expect, type Browser, type BrowserContext, type Locator, type Page, type TestInfo } from "@playwright/test";
import { driveUntil, viewRevision } from "./progress.ts";
import { startRoomGame } from "./startup.ts";

export type PlaytestDeck = { commander: string; cards: string };

export async function clickMove(page: Page, control: Locator, options?: Parameters<Locator["click"]>[0]) {
  const revision = await viewRevision(page);
  const physical = await control.getAttribute("data-fan-entry");
  if (physical && await control.getAttribute("aria-pressed") !== "true") {
    await control.click(options);
    await expect(control).toHaveAttribute("aria-pressed", "true");
    expect(await viewRevision(page)).toBe(revision);
  }
  await control.click(options);
  await expect.poll(() => viewRevision(page)).toBeGreaterThan(revision);
}

export async function pressMove(page: Page, control: Locator) {
  // Keyboard events do not wait for actionability like a pointer click.
  // In particular Keep is mounted while the opening hand is still dealing.
  await expect(control).toBeEnabled();
  const revision = await viewRevision(page);
  await control.press("Enter");
  await expect.poll(() => viewRevision(page)).toBeGreaterThan(revision);
}

export async function projectedPacket(page: Page) {
  const game = await page.locator(".game-shell").getAttribute("data-game-id");
  return page.evaluate(async (id) => {
    const tab = sessionStorage.getItem("commander-browser-tab");
    if (!tab) throw new Error("Missing a browser tab identity");
    const response = await fetch(`/api/v1/games/${id}/state?full=true`, {
      headers: { "X-Commander-Tab": tab }, credentials: "same-origin",
    });
    if (!response.ok) throw new Error(`Game state request returned ${response.status}`);
    return (await response.json()).packet;
  }, game);
}

export async function projectedState(page: Page) {
  return (await projectedPacket(page)).state;
}

// Keep WebGL, card motion, pointer picking and the normal camera enabled.
// Scenery has its own journeys. Incidental random maps can otherwise cost
// several seconds per pointer event on a software rasterizer.
export async function useQuietTable(page: Page) {
  await page.evaluate(async () => {
    const response = await fetch("/api/v1/me");
    if (!response.ok) throw new Error("A signed-in player is required to set a table preference");
    const { guest } = await response.json();
    const key = "np:tabletop:v1:" + guest.guest_id;
    const settings = JSON.parse(localStorage.getItem(key) ?? "{}");
    localStorage.setItem(key, JSON.stringify({ ...settings, environment: "quiet" }));
  });
}

export async function startPlaytestPod(
  browser: Browser, decks: readonly PlaytestDeck[], seed: number,
  viewport = { width: 1366, height: 650 },
  hostContext?: BrowserContext,
  onPage?: (page: Page) => void | Promise<void>,
  prepareHost?: (host: Page) => void | Promise<void>,
  entryPaths?: readonly ("/" | "/tabletop")[],
  beforeKeep?: (page: Page, index: number) => void | Promise<void>,
  keep = clickMove,
  renderer: "default" | "flat" | "quiet" = "default",
  start = startRoomGame,
): Promise<{ contexts: BrowserContext[]; pages: Page[] }> {
  const contexts = await Promise.all(decks.map((_, index) => index === 0 && hostContext
    ? hostContext : browser.newContext({ viewport })));
  try {
    const pages = await Promise.all(contexts.map((context) => context.pages()[0] ?? context.newPage()));
    if (onPage) await Promise.all(pages.map(onPage));
    const [host, ...opponents] = pages;
    await host.route(/\/api\/v1\/rooms$/, async (route) => {
      const request = route.request();
      await route.continue({
        postData: JSON.stringify({ ...request.postDataJSON(), seed }),
        headers: { ...request.headers(), "content-type": "application/json" },
      });
    });
    await Promise.all(pages.map(async (page, index) => {
      await page.goto(entryPaths?.[index] ?? "/");
      await page.getByTestId("display-name").fill(`Playtester ${"ABCD"[index]}`);
      await page.getByTestId("create-guest").click();
      await expect(page.getByRole("heading", { name: "Find your table" })).toBeVisible();
    }));
    // Rules and journal witnesses use the existing 2D setting. Running a
    // software GPU per player can starve the next seat's decision stream.
    // Renderer, motion and recovery scenarios keep their explicit settings.
    if (renderer === "flat") await Promise.all(pages.map(page => page.evaluate(async () => {
      const response = await fetch("/api/v1/me");
      if (!response.ok) throw new Error("Unable to select a table renderer for the rules witness");
      const { guest } = await response.json();
      const key = "np:tabletop:v1:" + guest.guest_id;
      const current = JSON.parse(localStorage.getItem(key) ?? "{}");
      localStorage.setItem(key, JSON.stringify({ ...current, scene: false }));
    })));
    const compactHost = host.locator(".meridian-host-panel details:not([open]) summary");
    if (await compactHost.isVisible()) await compactHost.click();
    await prepareHost?.(host);
    await host.getByTestId("room-size").selectOption(String(decks.length));
    await host.getByTestId("create-room").click();
    const invite = await host.getByTestId("room-invite").textContent();
    expect(invite).toBeTruthy();
    if (renderer === "quiet") {
      // Live tables share the host's map. A device preference only applies to
      // solo lessons. Use the normal host API even if the host plays Classic
      // and only one of the other seats needs a WebGL board.
      const map = await host.evaluate(async () => {
        const room = sessionStorage.getItem("commander-room");
        if (!room) throw new Error("The host has no room");
        const module = "/src/api.ts";
        const { api } = await import(module);
        return (await api.setTableMap(room, "quiet")).table_map;
      });
      expect(map).toBe("quiet");
    }
    await Promise.all(opponents.map(async (page, index) => {
      await page.getByTestId("invite-code").fill(invite!);
      await page.getByTestId("seat-select").selectOption("BCD"[index]);
      await page.getByTestId("join-room").click();
    }));
    await Promise.all(pages.map(async (page, index) => {
      const { commander, cards } = decks[index];
      await page.getByTestId("deck-paste-toggle").click();
      await page.getByTestId("deck-name").fill(`Playtest deck ${"ABCD"[index]}`);
      await page.getByTestId("commander-name").fill(commander);
      await page.getByTestId("deck-list").fill(`Commander:\n1 ${commander}\n\nMainboard:\n${cards}\n`);
      await page.getByTestId("submit-deck").click();
      await page.getByRole("button", { name: "Save as private", exact: true }).click();
      await expect(page.getByRole("button", { name: "Change deck", exact: true })).toBeVisible({ timeout: 60_000 });
    }));
    await start(host);
    for (const [index, page] of pages.entries()) {
      await beforeKeep?.(page, index);
      await keep(page, page.getByTestId("action-keep"));
    }
    return { contexts, pages };
  } catch (error) {
    // Preserve the original setup failure even when teardown has already closed a context.
    await Promise.allSettled(contexts.map((context) => context.close()));
    throw error;
  }
}

export function castOffer(page: Page, name: string) {
  return page.getByTestId("decision-panel").locator('[data-testid^="action-cast:"]').filter({ hasText: name }).first();
}

export function boardCard(page: Page, name: string) {
  return page.getByTestId("own-battlefield").locator(".card-tile").filter({
    has: page.getByText(name, { exact: true }),
  });
}

export async function submitSingleCleanupDiscard(pages: readonly Page[]): Promise<boolean> {
  for (const page of pages) {
    const direct = page.locator("[data-meridian-hand-choice]").filter({ hasText: "Select 1 card to discard" });
    if (await direct.isVisible()) {
      const submit = direct.getByTestId("submit-choice");
      if (!(await submit.isEnabled())) {
        await page.getByTestId("tabletop-hand").getByRole("button", { name: / · Hand/ }).first().press("Enter");
      }
      await clickMove(page, submit);
      return true;
    }
    const form = page.locator('[data-testid="decision-panel"][data-decision-kind="cleanup.discard"]')
      .getByTestId("contextual-decision");
    const submit = form.getByTestId("submit-choice");
    if (!(await submit.isVisible()) || !(await submit.isEnabled({ timeout: 250 }).catch(() => false))) continue;
    await form.locator('[data-testid^="choice-cards-"]').first().click();
    await clickMove(page, submit);
    return true;
  }
  return false;
}

export async function driveTo(pages: readonly Page[], target: Locator, testInfo: TestInfo, label: string) {
  const ready = async () => {
    if (!(await target.isVisible())) return false;
    try {
      return await target.isEnabled({ timeout: 250 });
    } catch (error) {
      if (!(error instanceof errors.TimeoutError)) throw error;
      // A slow read of a visible offer must not authorize passing its priority window.
      if (!(await target.isVisible())) return false;
      return target.isEnabled({ timeout: 5_000 });
    }
  };
  await driveUntil(pages, ready, testInfo, {
    label,
    overallMs: 180_000,
    noProgressMs: 30_000,
    advance: () => submitSingleCleanupDiscard(pages),
  });
}

export async function evidence(page: Page, testInfo: TestInfo, scenario: string) {
  const viewport = page.viewportSize();
  const label = `${scenario}-${viewport?.width}x${viewport?.height}`;
  const screenshot = testInfo.outputPath(`${label}.png`);
  await page.screenshot({ path: screenshot });
  await testInfo.attach(label, { path: screenshot, contentType: "image/png" });
}

// The rules journeys verify real decisions, keyboard navigation and public
// projections with the built-in 2D table. Tests that check rendering
// switches request the default scene and exercise real 3D placement.
export function startRulesPod(...args: Parameters<typeof startPlaytestPod>) {
  const [browser, decks, seed, viewport, host, setup, prepare, paths, beforeKeep, keep, renderer = "flat"] = args;
  return startPlaytestPod(browser, decks, seed, viewport, host, async page => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await setup?.(page);
  }, prepare, paths, beforeKeep, keep, renderer);
}
