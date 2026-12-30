import { expect, test, type Page } from "@playwright/test";
import { openGameMenu } from "./support/startup";
import { principal } from "./support/accountJourney";

async function capture(page: Page, file: string) {
  const dir = process.env.MTG_TABLETOP_EVIDENCE_DIR;
  if (dir) await page.screenshot({ path: dir + "/" + file + ".png", animations: "disabled" });
}
const source = (page: Page, button: string) => page.getByRole("group", { name: "Deck source" })
  .getByRole("button", { name: button, exact: true });
async function enter(page: Page) {
  await page.goto("/duel");
  await expect(page.getByRole("heading", { name: "Play a bot" })).toBeVisible();
  await expect(page.getByTestId("local-ai-start")).toBeVisible({ timeout: 45000 });
}

test("@browser-lifecycle direct bot duel stays guest-first and does not create a table on browse", async ({ page }) => {
  const writes: string[] = [];
  page.on("request", request => {
    const path = new URL(request.url()).pathname;
    if (request.method() === "POST" && /^\/api\/v1\/(guests|rooms)$/.test(path)) writes.push(path);
  });
  await page.goto("/tabletop");
  await expect(page.locator('a[href="#/campaign"]')).toHaveCount(0);
  await page.getByRole("link", { name: "Play a bot" }).click();
  const guestName = page.getByLabel("Guest name", { exact: true });
  await expect(guestName).toHaveValue("");
  await expect(page.getByTestId("local-ai-start")).toBeDisabled();
  await guestName.fill("   ");
  await expect(page.getByTestId("local-ai-start")).toBeDisabled();
  await guestName.fill("Field guest");
  await expect(page.getByTestId("local-ai-start")).toBeEnabled();
  await expect(page.getByRole("slider", { name: "AI difficulty" })).toHaveValue("5");
  await expect(page.getByLabel("Starting life")).toHaveValue("40");
  await expect(page.getByLabel("Table map", { exact: true })).toHaveValue("tide");
  await page.getByRole("button", { name: "Choose bot deck", exact: false }).click();
  await page.getByRole("button", { name: /Talrand.*Drake spells/ }).click();
  await page.getByRole("button", { name: /Choose your deck/ }).click();
  await page.getByRole("button", { name: /Show all \d+ decks/ }).click();
  await page.getByRole("button", { name: /Krenko.*Goblins/ }).click();
  await expect(page.getByRole("button", { name: /Change bot deck.*Talrand/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /Change your deck.*Krenko/ })).toBeVisible();
  await source(page, "Import").click();
  const start = page.getByTestId("local-ai-start");
  await expect(start).toBeDisabled();
  const upload = page.getByLabel("Load a text file");
  await upload.setInputFiles({ name: "Field.txt", mimeType: "text/plain", buffer: Buffer.from("99 Swamp") });
  await expect(page.getByRole("textbox", { name: "Deck list", exact: true })).toHaveValue("99 Swamp");
  await expect(start).toBeEnabled();
  await upload.setInputFiles({ name: "empty.txt", mimeType: "text/plain", buffer: Buffer.from("") });
  await expect(start).toBeDisabled();
  await expect(page.getByRole("alert")).toContainText("non-empty");
  await page.getByRole("button", { name: "Public link" }).click();
  await page.getByLabel("Public deck URL").fill("not a URL");
  await expect(start).toBeDisabled();
  await page.getByLabel("Public deck URL").fill("https://www.moxfield.com/decks/Example");
  await expect(start).toBeEnabled();
  await source(page, "My decks").click();
  await expect(page.getByText(/No profile/)).toBeVisible();
  expect(writes).toEqual([]);
});

test("Direct duel keeps maps, settings and cards in reach at small widths", async ({ page }) => {
  test.setTimeout(150000);
  await enter(page);
  await expect.poll(() => page.evaluate(() => [...document.querySelectorAll("button img")].every(
    image => (image as HTMLImageElement).complete))).toBe(true);
  for (const [width, height] of [[1536, 864], [1280, 720], [940, 768], [390, 844], [320, 720]]) {
    await page.setViewportSize({ width, height });
    await page.evaluate(() => window.scrollTo(0, 0));
    await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width + 1);
    await expect(page.getByTestId("local-ai-start")).toBeInViewport({ ratio: 1 });
    await capture(page, "duel-" + width);
    await page.getByTestId("local-ai-start").scrollIntoViewIfNeeded();
    await expect(page.getByTestId("local-ai-start")).toBeInViewport({ ratio: 1 });
    if (width === 390) {
      await page.getByTestId("duel").getByRole("slider").scrollIntoViewIfNeeded();
      await capture(page, "duel-phone-setup");
    }
  }
  await page.getByRole("button", { name: "Browse table maps" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Moonpool" }).click();
  await source(page, "Import").click();
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(321);
});

test("@browser-lifecycle a fresh duel link uses the remembered profile and leaves other seats isolated", async ({ context, page }) => {
  await page.goto("/tabletop");
  await page.getByTestId("display-name").fill("Red October");
  await page.getByTestId("create-guest").click();
  await expect(page.getByTestId("lobby-profile")).toContainText("Red October");
  const other = await context.newPage();
  await other.goto("/tabletop");
  await expect(other.getByTestId("create-guest")).toBeVisible();
  await other.close();
  const duel = await context.newPage();
  const creations: string[] = [];
  duel.on("request", request => {
    if (request.method() === "POST" && request.url().endsWith("/guests")) creations.push(request.url());
  });
  await enter(duel);
  await expect(duel.getByTestId("local-ai-start")).toBeEnabled();
  const bar = duel.locator(".lobby-shell > header");
  await expect(bar.getByRole("link", { name: "Duel a bot" })).toHaveAttribute("aria-current", "page");
  await expect(bar.getByRole("link", { name: "Join Discord" })).toBeVisible();
  await expect(bar.getByRole("link", { name: "Your profile" })).toContainText("Red October");
  await expect(duel.getByText("Red October", { exact: true })).toBeVisible();
  await expect(duel.getByLabel("Guest name", { exact: true })).toHaveCount(0);
  await duel.reload();
  await expect(duel.getByText("Red October", { exact: true })).toBeVisible();
  await duel.goto("/tabletop");
  await expect(duel.getByTestId("lobby-profile")).toContainText("Red October");
  await page.reload();
  await expect(page.getByTestId("lobby-profile")).toContainText("Red October");
  expect(creations).toEqual([]);
  await duel.close();
});

test("@browser-lifecycle signed-in bot navigation keeps the lobby and each matchup", async ({ page }, info) => {
  await page.goto("/tabletop");
  await page.getByTestId("display-name").fill("Test pilot");
  await page.getByTestId("create-guest").click();
  const nav = page.getByRole("navigation", { name: "Lobby" });
  const duel = nav.getByRole("link", { name: "Duel a bot" });
  const start = page.getByTestId("local-ai-start");
  const writes: string[] = [];
  page.on("request", request => {
    const path = new URL(request.url()).pathname;
    if (request.method() === "POST" && /^\/api\/v1\/(guests|rooms)$/.test(path)) writes.push(path);
  });
  const banner = page.locator(".lobby-profile-adventure .duel-invitation");
  for (const width of [320, 1366, 2400]) {
    await page.setViewportSize({ width, height: 900 });
    await expect(banner).toBeVisible();
    const art = await banner.evaluate(node => getComputedStyle(node, "::before").backgroundImage);
    expect(art).toMatch(/duel[-.].*svg|data:image\/svg/);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    if (process.env.MTG_TABLETOP_EVIDENCE_DIR) {
      await banner.screenshot({path: process.env.MTG_TABLETOP_EVIDENCE_DIR + "/duel-banner-" + width + ".png"});
    }
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await duel.click();
  await expect(duel).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("main")).toHaveCount(1);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Play a bot");
  await expect(start).toBeEnabled();
  await page.getByLabel("Account and tools", { exact: true }).click();
  await expect(page.getByTestId("account-settings")).toBeVisible();
  await page.keyboard.press("Escape");
  await page.getByLabel("Table map", { exact: true }).selectOption("grove");
  await page.getByLabel("Starting life").selectOption("20");
  await page.getByRole("slider", { name: "AI difficulty" }).press("ArrowLeft");
  await page.getByRole("button", { name: /Talrand.*Drake spells/ }).click();
  await page.screenshot({ path: info.outputPath("signed-in-duel.png") });
  async function phone(width: number) {
    await page.setViewportSize({ width, height: 844 });
    await expect(start).toBeInViewport({ ratio: 1 });
    await expect(duel).toBeInViewport({ ratio: 1 });
    const box = (await start.boundingBox())!;
    expect(box.y + box.height).toBeLessThanOrEqual((await nav.boundingBox())!.y);
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  }
  for (const width of [768, 320, 390]) await phone(width);
  await page.screenshot({ path: info.outputPath("signed-in-phone.png") });
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.getByRole("link", { name: /Four-player/ }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Commander with Local AI");
  await expect(duel).toHaveAttribute("aria-current", "page");
  await page.getByRole("button", { name: "Watch 4 AI" }).click();
  await page.screenshot({ path: info.outputPath("signed-in-pod.png") });
  await phone(390);
  await page.screenshot({ path: info.outputPath("signed-in-pod-phone.png") });
  await duel.click();
  await expect(page.getByRole("button", { name: /Change your deck.*Talrand/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /Talrand.*Drake spells/ })).toHaveCount(1);
  await expect(page.getByLabel("Starting life")).toHaveValue("20");
  await expect(page.getByRole("slider", { name: "AI difficulty" })).toHaveValue("4");
  await expect(page.getByLabel("Table map", { exact: true })).toHaveValue("grove");
  await page.getByRole("link", { name: /Four-player/ }).click();
  await expect(page.getByRole("button", { name: "Watch 4 AI" })).toHaveAttribute("aria-pressed", "true");
  await nav.getByRole("link", { name: "Tables", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Find your table" })).toBeVisible();
  await expect(duel).not.toHaveAttribute("aria-current", "page");
  expect(writes).toEqual([]);
});

test("@browser-lifecycle lobby navigation waits for bot setup cancellation", async ({ page }) => {
  await page.goto("/tabletop");
  await page.getByTestId("display-name").fill("Test pilot");
  await page.getByTestId("create-guest").click();
  const nav = page.getByRole("navigation", { name: "Lobby" });
  await nav.getByRole("link", { name: "Duel a bot" }).click();
  let release!: () => void;
  const held = new Promise<void>(resolve => { release = resolve; });
  const starts: string[] = [];
  page.on("request", req => { if (req.url().endsWith("/start")) starts.push(req.url()); });
  await page.route("**/api/v1/rooms/*/deck", route => route.fulfill({ json: {} }));
  await page.route("**/api/v1/rooms/*/local-ai-seats/B", async route => {
    await held;
    await route.fulfill({ json: {} });
  });
  const checking = page.waitForRequest(/\/local-ai-seats\/B$/);
  const left = page.waitForResponse(response => response.url().endsWith("/membership") && response.request().method() === "DELETE");
  try {
    await page.getByTestId("local-ai-start").click();
    await checking;
    await nav.getByRole("link", { name: "Tables", exact: true }).click();
    await expect(page).toHaveURL(/#\/duel$/);
    await expect(page.getByRole("alert")).toContainText("Cancel setup");
    await page.getByRole("button", { name: "Cancel setup" }).click();
  } finally {
    release();
  }
  expect((await left).ok()).toBe(true);
  await expect(page.getByTestId("local-ai-start")).toBeEnabled();
  await nav.getByRole("link", { name: "Tables", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Find your table" })).toBeVisible();
  expect(starts).toEqual([]);
});

test("A signed-in player can use a saved list against a discovered list", async ({ page }) => {
  test.skip(process.env.MTG_LOCAL_AI_LIVE !== "1", "Requires the pinned card database");
  test.setTimeout(240000);
  await page.goto("/tabletop");
  await page.getByTestId("display-name").fill("Field tester");
  await page.getByTestId("create-guest").click();
  await expect(page.getByTestId("lobby-profile")).toBeVisible();
  const owner = await principal(page);
  const guestCreates: string[] = [];
  page.on("request", req => {
    if (req.method() === "POST" && req.url().endsWith("/guests")) guestCreates.push(req.url());
  });
  const ids = await page.evaluate(async () => {
    const module = "/src/api.ts";
    const { api } = await import(module);
    const make = async (name: string, commander: string, land: string, shared: boolean) => {
      const { deck } = await api.saveDeckDraft({ name, public: shared, entries: [
        { name: commander, quantity: 1, board: "commander" },
        { name: land, quantity: 99, board: "mainboard" },
      ] });
      return deck.id;
    };
    return [await make("My river", "Talrand, Sky Summoner", "Island", false),
      await make("Lone lantern", "Sram, Senior Edificer", "Plains", true)];
  });
  await enter(page);
  await expect(page.getByLabel("Guest name", { exact: true })).toHaveCount(0);
  await expect(page.getByText("Field tester", { exact: true })).toBeVisible();
  await source(page, "My decks").click();
  await page.getByRole("button", { name: /My river/ }).click();
  await page.getByRole("button", { name: /Choose bot deck/ }).click();
  await source(page, "Discover").click();
  await page.getByLabel("Search decks").fill("Lone lantern");
  await page.getByRole("button", { name: /Lone lantern/ }).click();
  await page.getByLabel("Table map", { exact: true }).selectOption("grove");
  await capture(page, "duel-discover");
  const human = page.waitForRequest(r => r.method() === "PUT" && r.url().endsWith("/deck"));
  const ai = page.waitForRequest(r => r.method() === "PUT" && r.url().endsWith("/local-ai-seats/B"));
  await page.getByTestId("local-ai-start").click();
  expect((await human).postDataJSON()).toMatchObject({ saved_deck_id: ids[0], decklist: "" });
  expect((await ai).postDataJSON()).toMatchObject({ public_deck_id: ids[1], difficulty: 5 });
  await awaitReady(page);
  const roomId = await page.evaluate(() => sessionStorage.getItem("commander-room"));
  expect(roomId).toBeTruthy();
  await page.reload();
  await awaitReady(page);
  expect(await page.evaluate(() => sessionStorage.getItem("commander-room"))).toBe(roomId);
  await page.getByTestId("action-keep").click();
  await expect(page.getByTestId("action-keep")).toHaveCount(0);
  await openGameMenu(page);
  await page.getByTestId("action-concede").click();
  await page.getByTestId("choice-dialog").getByTestId("submit-choice").click();
  await page.getByTestId("game-over-banner").getByRole("button", { name: "Leave room" }).click();
  await expect(page.getByTestId("lobby-profile")).toContainText("Field tester");
  expect(await principal(page)).toBe(owner);
  expect(guestCreates).toEqual([]);
  await capture(page, "duel-return");
});

async function awaitReady(page: Page) {
  const ready = page.getByTestId("action-keep");
  await expect(ready.or(page.getByRole("alert"))).toBeVisible({ timeout: 150000 });
  const message = await page.getByRole("alert").allTextContents();
  expect(message).toEqual([]);
  await expect(ready).toBeEnabled();
  await expect(page.locator("[data-hand-print]")).toHaveCount(7);
  await expect(page.locator(".game-shell")).not.toHaveAttribute("inert");
}

test("Guest launches a private match with an imported list and Navigator", async ({ page }) => {
  test.skip(process.env.MTG_LOCAL_AI_LIVE !== "1", "Requires the pinned card database");
  test.setTimeout(220000);
  await enter(page);
  await page.getByLabel("Guest name", { exact: true }).fill("River guest");
  await source(page, "Import").click();
  await page.getByRole("textbox", { name: "Deck list", exact: true }).fill("Commander:\n1 Talrand, Sky Summoner\n\nMainboard:\n99 Island");
  const writes: string[] = [];
  page.on("request", req => {
    if (/\/(codex|providers|me\/decks\/draft)\b/.test(new URL(req.url()).pathname)) writes.push(req.url());
  });
  await capture(page, "duel-import");
  const checking = page.waitForRequest(r => r.method() === "PUT" && r.url().endsWith("/deck"));
  const room = page.waitForRequest(r => r.method() === "POST" && r.url().endsWith("/rooms"));
  const beginning = performance.now();
  await page.getByTestId("local-ai-start").click();
  expect((await room).postDataJSON()).toMatchObject({ visibility: "invite", player_count: 2 });
  expect((await checking).postDataJSON()).toMatchObject({ import_visibility: "session", decklist: expect.stringMatching(/99 Island/) });
  await awaitReady(page);
  console.log("Imported deck click to live hand (ms)", Math.round(performance.now() - beginning));
  await capture(page, "duel-import-hand");
  expect(writes).toEqual([]);
});
