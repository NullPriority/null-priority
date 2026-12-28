import { expect, test, type Page } from "@playwright/test";
import { clickMove, projectedPacket, startPlaytestPod } from "./support/playtest.ts";
import { startRoomGame } from "./support/startup.ts";
import { serveOfflinePrints } from "./support/offlinePrints.ts";

const names = ["Meridian host", "Meridian pilot B", "Meridian pilot C", "Classic pilot D"];

async function signIn(page: Page, entry: string, name: string) {
  await page.goto(entry);
  await page.getByTestId("display-name").fill(name);
  await page.getByTestId("create-guest").click();
}

test("@T21 Null Keeper profile selection follows the authenticated owner across reloads", async ({page}) => {
  const guest = { guest_id: "a".repeat(32), display_name: "Same name", expires_at: "2099-01-01", can_use_keeper: true };
  await page.route("**/api/v1/**", route => {
    const send = (json: object) => route.fulfill({ json });
    switch (new URL(route.request().url()).pathname) {
      case "/api/v1/system": return send({ card_data: { ready: true } });
      case "/api/v1/me": return send({ guest });
      case "/api/v1/me/games": return send({ games: [] });
      case "/api/v1/me/presence": return send({ invites: [], available: true });
      case "/api/v1/me/table-preferences": return send({ guest_id: guest.guest_id, preferences: {}, colors: null });
      case "/api/v1/me/profile": return send({ guest, games: [], stats: { games: 0, wins: 0, losses: 0, draws: 0 },
        lifetime: { completed: 0, wins: 0, losses: 0, draws: 0, pending: 0, unavailable: 0, aborted: 0, unfinished: 0 } });
      case "/api/v1/me/profile/community": return send({ profile: { public: false, id: null }, following: [] });
      default: return route.fulfill({ status: 404, json: {} });
    }
  });
  await page.goto("/tabletop#/profile");
  const defaults = page.getByRole("button", {name:"Default deck style", exact:true});
  const studio = page.getByRole("dialog", {name:"Default deck style", exact:true});
  const character = studio.getByRole("button", {name:"Character", exact:true});
  const keeper = studio.getByRole("button", {name:"Null Keeper", exact:true});
  await defaults.click();
  await character.click();
  await keeper.click();
  await studio.getByRole("button", {name:"Save style"}).click();
  await expect(defaults).toContainText("Null Keeper");
  await page.reload();
  await expect(defaults).toContainText("Null Keeper");
  guest.can_use_keeper = false;
  await page.reload();
  await expect(defaults).toContainText("Seat character");
  await defaults.click();
  await character.click();
  await expect(studio.getByRole("button", {name:"Iron Rook", exact:true})).toBeVisible();
  await expect(keeper).toHaveCount(0);
});

test("@browser-production-root the Meridian-only build uses Meridian from the root and the existing table URL", async ({ browser }) => {
  // Two independent software WebGL contexts plus a cold reload.
  test.setTimeout(300_000);
  const { contexts, pages } = await startPlaytestPod(browser, [
    { commander: "Yargle and Multani", cards: "99 Swamp" },
    { commander: "Mishra, Eminent One", cards: "99 Island" },
  ], 8411, { width: 1366, height: 768 }, undefined, undefined, undefined, ["/", "/tabletop/"]);
  try {
    for (const page of pages) {
      await expect(page.locator(".game-shell")).toHaveAttribute("data-tabletop", "true");
      await expect(page.getByTestId("meridian-field")).toBeVisible();
      await expect(page.getByTestId("switch-table-renderer")).toHaveCount(0);
      await expect(page.getByRole("button", { name: "Switch to Classic", exact: true })).toHaveCount(0);
    }
    await pages[0].reload();
    await expect(pages[0].getByTestId("meridian-field")).toBeVisible();
    expect(new URL(pages[0].url()).pathname).toBe("/");
    expect(new URL(pages[1].url()).pathname).toBe("/tabletop");
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});

test("@browser-lifecycle @T21 keeps four isolated lobby seats with Meridian room rules and resume", async ({ browser }, info) => {
  // Five clients can share a single software WebGL process on Linux.
  test.setTimeout(process.env.CI ? 480_000 : 180_000);
  const context = await browser.newContext({ viewport: { width: 1366, height: 768 }, reducedMotion: "reduce" });
  const observed = new Map<Page, string[]>();
  async function openPage() {
    const page = await context.newPage();
    // Exercise the actual texture decoder without requiring the image CDN
    // to unblock the first painted frame on every seat and the spectator.
    await serveOfflinePrints(page, "Yargle and Multani", "Swamp");
    const requests: string[] = [];
    observed.set(page, requests);
    page.on("request", request => {
      const path = new URL(request.url()).pathname;
      if (/BoardCanvas|react-three_fiber/.test(path)) requests.push(path);
    });
    return page;
  }
  const evidence = process.env.MTG_TABLETOP_EVIDENCE_DIR;
  async function screenshot(page: Page, name: string) {
    if (evidence) await page.screenshot({ path: `${evidence}/${info.project.name}-${name}.png`, animations: "disabled", mask: [page.getByTestId("room-invite")], maskColor: "#14262b" });
  }

  try {
    const pages = [];
    for (const [index, name] of names.entries()) {
      const page = await openPage();
      await signIn(page, index === 3 ? "/" : "/tabletop", name);
      await expect(page.getByRole("heading", { name: "Find your table" })).toBeVisible();
      pages.push(page);
    }
    const [host, pilot, , classic] = pages;
    const lobby = host.locator("main[data-meridian-lobby]");
    await expect(lobby.getByRole("region", { name: "Join by invite" })).toBeVisible();
    await expect(lobby.getByRole("region", { name: "Host a table" })).toBeVisible();
    await expect(lobby.getByText("Guest", { exact: true })).toBeVisible();
    await expect(lobby.getByRole("link", { name: "Decks", exact: true })).toBeVisible();
    await lobby.locator(".np-more > summary").click();
    await expect(lobby.getByRole("link", { name: "Artwork gallery" })).toHaveCount(0);
    await host.keyboard.press("Escape");
    await expect(classic.locator("[data-meridian-lobby]")).toHaveCount(0);
    await screenshot(host, "meridian-lobby");
    await lobby.getByRole("link", { name: "Decks", exact: true }).click();
    await expect(lobby.getByRole("heading", { name: "Your decks", exact: true })).toBeVisible();
    await lobby.getByRole("link", { name: "Your profile" }).click();
    await expect(lobby.getByRole("heading", { name: "Recent games", exact: true })).toBeVisible();
    await lobby.getByRole("link", { name: "Null Priority", exact: true }).click();
    await expect(lobby.getByRole("region", { name: "Join by invite" })).toBeVisible();
    expect(observed.get(host)).toEqual([]);
    await host.getByTestId("create-room").click();
    const hostFigure = host.getByTestId("seat-A").locator(".meridian-seat-portrait img");
    await expect(hostFigure).toHaveAttribute("src", "/assets/figures/rook.webp");
    await expect.poll(() => hostFigure.evaluate(n => (n as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
    await expect(host.getByTestId("seat-B").locator(".meridian-seat-portrait img")).toHaveCount(0);
    const manageTable = host.locator(".room-management summary");
    await expect(host.getByTestId("replace-invite")).toBeHidden();
    await manageTable.click();
    await expect(host.getByTestId("replace-invite")).toBeVisible();
    await manageTable.press("Escape");
    await expect(manageTable).toBeFocused();
    await expect(host.getByTestId("replace-invite")).toBeHidden();
    const invite = await host.getByTestId("room-invite").textContent();
    expect(invite).toBeTruthy();

    for (const [index, page] of pages.entries()) {
      if (!index) continue;
      await page.getByTestId("invite-code").fill(invite!);
      await page.getByTestId("seat-select").selectOption("ABCD"[index]);
      await page.getByTestId("join-room").click();
    }
    for (const [index, page] of pages.entries()) {
      const seat = page.getByTestId("seat-" + "ABCD"[index]);
      await expect(seat).toHaveClass(/\bmine\b/);
      await expect(seat).toContainText(names[index]);
      await expect(page.locator(".seat-card.mine")).toHaveCount(1);
    }
    await expect(host.locator(".meridian-seat-portrait")).toHaveCount(4);
    await expect(classic.locator(".meridian-seat-portrait")).toHaveCount(0);
    await expect(pilot.getByTestId("seat-B")).toContainText("Choosing a deck");

    for (const requests of observed.values()) expect(requests).toEqual([]);
    await host.getByRole("button", { name: "Browse table maps" }).click();
    const mapGallery = host.getByRole("dialog", { name: "Choose a table map" });
    await expect(mapGallery.locator(".table-map-grid button")).toHaveCount(24);
    await expect.poll(() => mapGallery.locator("img").evaluateAll(images =>
      images.every(image => (image as HTMLImageElement).naturalWidth === 320))).toBe(true);
    await mapGallery.getByRole("button", { name: "Moonpool" }).click();
    await expect(host.getByLabel("Table map", { exact: true })).toHaveValue("tide");
    await expect(pilot.getByRole("button", { name: "Browse table maps" })).toHaveCount(0);
    await expect(pilot.locator(".room-ready-summary")).toContainText("Moonpool");
    await expect(pilot.getByLabel("Table map", { exact: true })).toHaveCount(0);

    const ruleZero = host.getByRole("region", { name: "Room rules", exact: true });
    await ruleZero.getByRole("button", { name: "Edit room rules" }).click();
    await ruleZero.getByLabel("Commander bracket").selectOption("3");
    await ruleZero.getByLabel("House rules").fill("Discuss extra turns before starting.");
    await ruleZero.getByRole("button", { name: "Save room rules" }).click();
    await expect(pilot.getByRole("region", { name: "Room rules", exact: true })).toContainText("Discuss extra turns before starting.");

    await Promise.all(pages.map(async (page, index) => {
      await page.getByTestId("deck-paste-toggle").click();
      await page.getByTestId("deck-name").fill("Lobby deck " + (index + 1));
      await page.getByTestId("commander-name").fill("Yargle and Multani");
      await page.getByTestId("deck-list").fill("Commander:\n1 Yargle and Multani\n\nMainboard:\n99 Swamp");
      await page.getByTestId("submit-deck").click();
      await page.getByRole("button", { name: "Save as private", exact: true }).click();
      await expect(page.getByRole("button", { name: "Change deck", exact: true })).toBeVisible({ timeout: 60_000 });
    }));
    await expect(host.getByText("4 of 4 decks ready")).toBeVisible();
    await expect(host.getByText("4 of 4 submitted decks have full card coverage")).toBeVisible();
    await expect(pilot.locator(".room-coverage")).toHaveCount(0);
    await expect(host.locator(".start-bar")).toHaveCSS("position", "static");
    await expect(host.locator(".meridian-room-seating")).toContainText("Discuss extra turns before starting.");
    for (const page of pages.slice(0, 3)) await expect.poll(() => observed.get(page)?.length).toBeGreaterThan(0);
    expect(observed.get(classic)).toEqual([]);
    await host.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
    await screenshot(host, "meridian-lobby-ready");
    await host.setViewportSize({ width: 390, height: 740 });
    await expect.poll(() => host.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)).toBeLessThanOrEqual(1);
    await host.evaluate(() => window.scrollTo({ top: 0, behavior: "instant" }));
    await expect(host.locator(".start-bar")).toHaveCSS("position", "static");
    await screenshot(host, "meridian-lobby-narrow");
    await host.setViewportSize({ width: 1366, height: 768 });

    await startRoomGame(host);
    await pilot.bringToFront();
    const pilotBoard = pilot.getByTestId("meridian-field").locator("canvas[data-environment=tide]");
    await expect(pilotBoard).toBeVisible({ timeout: 55_000 });
    await expect(pilotBoard).toHaveAttribute("data-texture-ready", /^[1-9]\d*$/);
    for (const page of pages) await clickMove(page, page.getByTestId("action-keep"));
    const oldGame = await host.locator(".game-shell").getAttribute("data-game-id");
    expect(oldGame).toBeTruthy();

    const watcher = await openPage();
    await signIn(watcher, "/tabletop#/invite/" + invite, "Meridian watcher");
    await expect(watcher.locator("main[data-meridian-lobby]")).toBeVisible();
    await expect(watcher.getByTestId("invite-code")).toHaveValue(invite!);
    expect(observed.get(watcher)).toEqual([]);
    await watcher.getByTestId("watch-room").click();
    await expect(watcher.locator(".game-shell")).toHaveAttribute("data-game-id", oldGame!);
    await expect(watcher.getByTestId("tabletop-hand")).toHaveCount(0);
    expect((await projectedPacket(watcher)).principal).toBe("spectator");

    await host.evaluate(() => {
      sessionStorage.removeItem("commander-room");
      for (const key of Object.keys(localStorage)) if (key.includes('"table-map"')) localStorage.removeItem(key);
    });
    await host.goto("/tabletop");
    const resume = host.getByRole("region", { name: "Resume a game", exact: true });
    await expect(resume.getByRole("button", { name: "Resume game", exact: true })).toBeVisible();
    const join = host.getByRole("region", { name: "Join by invite" });
    const resumeBox = (await resume.boundingBox())!;
    expect(resumeBox.y + resumeBox.height).toBeLessThan((await join.boundingBox())!.y);
    await screenshot(host, "meridian-lobby-resume");
    await resume.getByRole("button", { name: "Resume game", exact: true }).click();
    await expect(host.locator(".game-shell")).toHaveAttribute("data-game-id", oldGame!);
    await expect(host.getByTestId("meridian-field").locator("canvas[data-environment=tide]")).toBeVisible({ timeout: 55_000 });
    await expect(host.getByTestId("tabletop-hand")).toBeVisible();
    expect((await projectedPacket(host)).principal).toBe("pilot:A");
    expect(observed.get(classic)).toEqual([]);
  } finally {
    await context.close();
  }
});
