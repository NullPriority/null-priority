import { expect, test, type Page } from "@playwright/test";
import { openGameMenu } from "./support/startup";
import type { CampaignSave, Catalog, Receipt } from "../src/campaign/types";

async function capture(page: Page, name: string) {
  const dir = process.env.MTG_TABLETOP_EVIDENCE_DIR;
  if (dir) await page.screenshot({
    path: dir + "/campaign-" + name + ".png", animations: "disabled", fullPage: true,
  });
}

async function fit(page: Page, width: number, name: string) {
  await page.setViewportSize({ width, height: 850 });
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  await capture(page, name);
}

async function begin(page: Page, commander = "Sram, Senior Edificer") {
  await page.goto("/campaign");
  await expect(page.getByRole("heading", { name: "The Ember March" })).toBeVisible({ timeout: 45000 });
  await page.getByLabel("Guest name").fill("River");
  await page.getByRole("button", { name: commander, exact: true }).click();
  await page.getByRole("button", { name: "Begin campaign" }).click();
  await expect(page.getByRole("navigation", { name: "Campaign" })).toBeVisible({ timeout: 45000 });
}

test("@browser-lifecycle Campaign is a primary option and a catalog failure stays recoverable", async ({ page }) => {
  await page.route("**/api/v1/system", async route => {
    const response = await route.fetch();
    const system = await response.json();
    await route.fulfill({ response, json: { ...system, browser: { ...system.browser, show_campaign: true } } });
  });
  await page.route("**/api/v1/campaign/catalog", route => route.fulfill({ status: 503, json: { detail: "Catalog unavailable" } }));
  await page.goto("/tabletop");
  const campaign = page.getByRole("link", { name: "Commander Campaign", exact: true });
  await expect(campaign).toBeVisible();
  await fit(page, 1280, "welcome");
  await fit(page, 320, "welcome-phone");
  await campaign.click();
  await expect(page.getByRole("alert")).toContainText("Catalog unavailable");
  await expect(page.getByRole("button", { name: "Refresh save" })).toBeEnabled();
  await page.getByRole("button", { name: "Back to Null Priority" }).click();
  await expect(page.getByTestId("create-guest")).toBeVisible();
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.getByTestId("display-name").fill("Scout");
  await page.getByTestId("create-guest").click();
  const more = page.locator(".np-more > summary");
  await more.click();
  await expect(page.getByRole("navigation", { name: "Lobby", exact: true }).getByRole("link", { name: "Campaign" })).toBeVisible();
  await more.click();
  await expect(page.getByRole("link", { name: "Play Local AI" })).toBeAttached();
  await expect(page.getByTestId("create-room")).toBeAttached();
  await fit(page, 320, "home-phone");
  await expect.poll(() => campaign.evaluate(link => link.scrollWidth <= link.clientWidth + 1)).toBe(true);
  await fit(page, 1280, "home");
});

test("Campaign live · compare starters and preview both packs without a guest or a grant", async ({ page }) => {
  test.skip(process.env.MTG_CAMPAIGN_LIVE !== "1", "Requires the pinned card database");
  test.setTimeout(180000);
  const writes: string[] = [];
  page.on("request", request => {
    const path = new URL(request.url()).pathname;
    if (request.method() === "POST" && ["/api/v1/guests", "/api/v1/campaign"].includes(path)) writes.push(path);
  });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.goto("/#/campaign");
  const gallery = page.getByRole("group", { name: "Choose your commander" });
  await expect(gallery).toBeVisible({ timeout: 45000 });
  await expect(gallery.getByRole("button")).toHaveCount(6);
  await expect(gallery.getByRole("button").first()).toHaveAccessibleName("Sram, Senior Edificer");
  await expect(gallery.getByRole("button").first()).toContainText(/B[12]/);
  const showAll = page.getByRole("button", { name: "Show all 13" });
  await showAll.click();
  const roster = page.getByRole("dialog", { name: "All starting commanders" });
  const all = roster.getByRole("group", { name: "All commanders" });
  await expect(all.getByRole("button")).toHaveCount(13);
  await expect(all.getByRole("button", { name: /Balmor|Juri|Emmara|Elas il-Kor/ })).toHaveCount(0);
  const total = await all.getByRole("button").count();
  await capture(page, "all-starters");
  await roster.getByLabel("Filter commanders by color").selectOption("W");
  await expect(all.getByRole("button", { name: /Kemba/ })).toBeVisible();
  await expect(all.getByRole("button", { name: /Torbran/ })).toHaveCount(0);
  await all.getByRole("button", { name: /Kemba/ }).click();
  await expect(roster).toHaveCount(0);
  await expect(gallery.getByRole("button", { name: /Kemba/ })).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator(".em-chosen .em-signatures").getByRole("button").first()).toBeVisible();
  await expect(gallery.getByRole("button", { name: /Balmor|Juri|Emmara|Elas il-Kor/ })).toHaveCount(0);
  await expect(gallery.getByRole("button", { name: /Tatyova/ })).toContainText("Advanced");
  await expect(page.getByRole("button", { name: "Privacy Notice" })).toBeAttached();
  await gallery.getByRole("button", { name: "Goreclaw, Terror of Qal Sisma" }).click();
  await fit(page, 1280, "gallery");
  await expect(page.getByRole("button", { name: "Begin campaign" })).toBeInViewport({ ratio: 1 });
  const allies = page.getByRole("button", { name: "Meet your allies" });
  await allies.click();
  const previewRoutes = page.getByRole("dialog", { name: "Allies for Goreclaw" });
  await expect(previewRoutes.getByRole("article")).toHaveCount(2);
  await expect(previewRoutes).toContainText("Rishkar");
  await expect(previewRoutes).toContainText("Add Blue");
  await expect(previewRoutes).toContainText("Add White");
  await capture(page, "routes");
  await fit(page, 320, "routes-phone");
  await previewRoutes.getByRole("button", { name: /^Explore / }).first().click();
  await expect(page.getByText("Review the 99 cards in your library")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(previewRoutes).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(allies).toBeFocused();
  await page.setViewportSize({ width: 1280, height: 850 });
  await page.getByRole("button", { name: "Compare decks" }).click();
  const compare = page.getByRole("dialog", { name: "Compare starter decks" });
  await expect(compare.getByRole("button", { name: /^Choose / })).toHaveCount(total);
  await capture(page, "compare");
  await compare.getByRole("button", { name: "Choose Tatyova" }).click();
  await expect(allies).toHaveCount(0);
  await fit(page, 320, "gallery-phone");
  await expect(page.getByRole("button", { name: "Begin campaign" })).toBeInViewport({ ratio: 1 });
  const button = await page.getByRole("button", { name: "Begin campaign" }).boundingBox();
  const chosen = await page.getByRole("heading", { name: "Tatyova, Benthic Druid" }).boundingBox();
  expect(button!.y + button!.height).toBeLessThanOrEqual(chosen!.y);
  await fit(page, 390, "gallery-mobile");
  await page.getByRole("button", { name: "Inspect commander" }).click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.keyboard.press("Escape");
  await fit(page, 1280, "gallery-selected");
  const trigger = page.getByRole("button", { name: "Preview a pack" });
  await trigger.focus();
  await page.keyboard.press("Enter");
  const preview = page.getByRole("dialog", { name: "Pack preview" });
  await expect(preview).toContainText("grants no cards or gold");
  await capture(page, "preview");
  await preview.getByRole("button", { name: "Open pack" }).click();
  const cards = preview.getByRole("list", { name: "Cards in this pack" });
  await expect(cards.getByRole("listitem")).toHaveCount(5);
  await preview.getByRole("button", { name: "Boss", exact: true }).click();
  await preview.getByRole("button", { name: "Show cards now" }).click();
  await expect(cards.getByRole("listitem")).toHaveCount(5);
  await expect(preview.getByText(/Replay only/)).toHaveCount(0);
  await preview.getByRole("button", { name: "Close preview" }).click();
  await expect(trigger).toBeFocused();
  await expect(page.getByLabel("Guest name")).toBeVisible();
  expect(writes).toEqual([]);
});

test("Campaign live · guest, deck substitution, a purchase and reload", async ({ page }) => {
  test.skip(process.env.MTG_CAMPAIGN_LIVE !== "1", "Requires the pinned card database");
  test.setTimeout(240000);
  const failures: string[] = [];
  page.on("pageerror", error => failures.push(error.message));
  await page.goto("/#/campaign");
  await expect(page.getByRole("heading", { name: "Choose your commander" })).toBeVisible({ timeout: 45000 });
  await fit(page, 1366, "entry");
  await expect(page.getByRole("button", { name: "Begin campaign" })).toBeInViewport({ ratio: 1 });
  await fit(page, 360, "entry-narrow");
  await page.setViewportSize({ width: 1366, height: 880 });
  await begin(page);
  await expect(page.getByRole("heading", { name: /Two fronts/ })).toBeVisible();
  await expect(page.getByRole("button", { name: /Review duel · Defend/ })).toHaveCount(2);
  await expect(page.locator("[data-frontier-map]")).not.toHaveAttribute("data-renderer", "loading", { timeout: 30000 });
  await fit(page, 1366, "frontier");
  await fit(page, 360, "frontier-narrow");
  await page.setViewportSize({ width: 1366, height: 880 });
  await page.getByLabel("Next reward focus").selectOption("artifacts");
  await expect(page.getByLabel("Next reward focus")).toHaveValue("artifacts");
  const nav = page.getByRole("navigation", { name: "Campaign" });
  await nav.getByRole("button", { name: "Shop" }).click();
  await page.getByLabel("Within budget").check();
  await capture(page, "market");
  await page.getByRole("button", { name: /40 gold/ }).first().click();
  await page.getByRole("button", { name: "Buy for 40 gold" }).click();
  await expect(page.getByRole("status")).toContainText("added to your reserves");
  await page.getByRole("button", { name: "Compare in deck editor" }).click();
  await expect(page.getByRole("region", { name: "Visual deck editor" })).toContainText("100 cards in deck");
  await page.locator('[data-deck-entry="1"]').first().click();
  await page.getByLabel("Mark flexible").check();
  await page.getByRole("button", { name: /^Swap out / }).click();
  await page.getByRole("button", { name: /^Bring in / }).first().click();
  await expect(page.getByRole("dialog")).toContainText("100 cards after swap");
  await capture(page, "swap");
  await page.getByRole("button", { name: "Swap cards" }).click();
  await expect(page.getByRole("region", { name: "Visual deck editor" })).toContainText("100 cards in deck");
  await page.getByLabel("Deck name").fill("Road team");
  await page.getByRole("button", { name: "Save & use Field" }).click();
  await expect(page.getByRole("button", { name: "Save & use Field" })).toBeDisabled();
  await expect(page.getByText("Your active loadout is saved.")).toBeVisible();
  await fit(page, 1366, "deck");
  await fit(page, 360, "deck-narrow");
  await page.reload();
  await expect(page.getByLabel("Next reward focus")).toHaveValue("artifacts");
  await expect(page.getByText("20 gold", { exact: true })).toBeVisible();
  await nav.getByRole("button", { name: "Deck", exact: true }).click();
  await expect(page.getByLabel("Deck name")).toHaveValue("Road team");
  expect(failures).toEqual([]);
});

test("Campaign live · compare fronts, enter a real duel and return without forfeiting", async ({ page }) => {
  test.skip(process.env.MTG_CAMPAIGN_LIVE !== "1", "Requires the pinned card database");
  test.setTimeout(480000);
  await begin(page);
  await page.getByRole("button", { name: /Review duel · Defend/ }).first().click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("will fall, even if you win");
  await expect(dialog).toContainText("frontier-duel-v1");
  await expect(dialog).toContainText("draw or surrender");
  await capture(page, "briefing");
  await dialog.getByRole("button", { name: "Start duel" }).click();
  await expect(page.getByTestId("open-game-menu")).toBeVisible({ timeout: 150000 });
  const game = await page.locator(".game-shell").getAttribute("data-game-id");
  expect(game).toBeTruthy();
  await openGameMenu(page);
  await expect(page.getByRole("button", { name: "Leave room" })).toHaveCount(0);
  await page.getByRole("button", { name: "Return to campaign" }).click();
  await expect(page.getByRole("button", { name: "Resume duel" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Edit deck" })).toHaveCount(0);
  await page.reload();
  await page.getByRole("button", { name: "Resume duel" }).click();
  await expect(page.getByTestId("open-game-menu")).toBeVisible({ timeout: 45000 });
  await expect(page.locator(".game-shell")).toHaveAttribute("data-game-id", game!);
  await page.getByTestId("action-keep").click();
  await openGameMenu(page);
  await page.getByTestId("action-concede").click();
  const confirmation = page.getByTestId("choice-dialog");
  await expect(confirmation).toContainText("Concede game");
  await confirmation.getByTestId("submit-choice").click();
  const end = page.getByTestId("game-over-banner");
  await expect(end.getByRole("button", { name: "Start a new game" })).toHaveCount(0);
  await end.getByRole("button", { name: "Return to campaign" }).click();
  await expect(page.getByRole("heading", { name: "Choose an expedition" })).toBeVisible();
  await expect(page.getByText("80 gold", { exact: true })).toBeVisible();
  await expect(page.getByText("Surrender ·", { exact: false })).toBeVisible();
  await expect(page.getByRole("button", { name: /Review liberation/ })).toHaveCount(2);
  await capture(page, "settlement");
  await page.reload();
  await expect(page.getByText("80 gold", { exact: true })).toBeVisible();
  await page.getByRole("navigation", { name: "Campaign" }).getByRole("button", { name: "Boss" }).click();
  await expect(page.getByRole("heading", { name: "Enemy reinforcements" })).toBeVisible();
  await expect(page.getByText("Enters deck")).toHaveCount(2);
  await capture(page, "scout");

  // The second resolved expedition unlocks an optional alliance even if both
  // duels were lost. Staying with the first commander must be a zero-write action.
  await checkAlliance(page);
});

async function checkAlliance(page: Page) {
  const actions: string[] = [];
  page.on("request", request => {
    if (request.url().endsWith("/api/v1/campaign") && request.method() === "POST") {
      const op = request.postDataJSON().action.op;
      if (op === "lead" || op === "recruit" || op === "mentor") actions.push(op);
    }
  });
  const nav = page.getByRole("navigation", { name: "Campaign" });
  const map = nav.getByRole("button", { name: "Frontier" });
  await map.click();
  const review = page.getByRole("button", { name: "Review allies" });
  await expect(review).toHaveCount(0);
  await page.getByRole("button", { name: /^Meet your mentors?$/ }).click();
  const mentor = page.getByRole("dialog", { name: "Choose a mentor" });
  const mentors = mentor.getByRole("group", { name: "Available mentors" });
  await expect(mentors.getByRole("button", { name: /Kemba/ })).toBeVisible();
  await expect(mentors.getByRole("button", { name: /Adeline/ })).toBeVisible();
  await expect(mentor).toContainText("without spending an alliance");
  await capture(page, "mentors");
  await mentor.getByRole("button", { name: "Not now" }).click();
  expect(actions).toEqual([]);
  await page.getByRole("button", { name: "Review duel · Raid the supply caravan" }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Start duel" }).click();
  await page.getByTestId("action-keep").click({ timeout: 150000 });
  await openGameMenu(page);
  await page.getByTestId("action-concede").click();
  await page.getByTestId("choice-dialog").getByTestId("submit-choice").click();
  await page.getByTestId("game-over-banner").getByRole("button", { name: "Return to campaign" }).click();
  await review.click({ timeout: 60000 });
  const options = page.getByRole("group", { name: "Available allies" });
  await expect(options.getByRole("button")).toHaveCount(2);
  await expect(page.getByText(/New commander · Adds/)).toBeVisible();
  const gradual = page.getByRole("button", { name: "Siege · Gradual change" });
  await expect(gradual).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Field · Full kit" }).click();
  await expect(page.getByText(/Mana base ·/)).toBeVisible();
  await capture(page, "alliance");
  await page.getByRole("button", { name: /^Recruit .* · Field$/ }).click();
  await expect(page.getByRole("dialog")).toContainText("Start with Field");
  await page.getByRole("button", { name: "Go back" }).click();
  await page.getByRole("button", { name: "Siege · Gradual change" }).click();
  const changes = page.getByRole("region", { name: "Siege changes" });
  await expect(changes).toContainText(/Keep \d+ of the 99 library cards/);
  await expect(changes.getByRole("button").first()).toBeVisible();
  await changes.scrollIntoViewIfNeeded();
  await capture(page, "gradual");
  await page.getByRole("button", { name: "Not now" }).click();
  expect(actions).toEqual([]);
  await page.reload();
  await review.click();
  await options.getByRole("button").last().click();
  await page.getByRole("button", { name: /^Recruit .* · Siege$/ }).click();
  await expect(page.getByRole("dialog")).toContainText("Start with Siege");
  const result = page.waitForResponse(response => response.url().endsWith("/api/v1/campaign") &&
    response.request().method() === "POST" && response.request().postDataJSON().action.op === "recruit",
    { timeout: 90000 });
  await page.getByRole("button", { name: "Recruit & lead" }).click();
  const received = await result;
  expect(received.ok()).toBeTruthy();
  const save: CampaignSave = await received.json();
  expect(save.state?.recruits).toEqual([save.state?.starter]);
  expect(save.state?.selected).toBe("Siege");
  expect(save.state?.origin).toBe("sram");
  expect(save.state?.starter).not.toBe("sram");
  expect(save.state?.step).toBe(3);
  expect(save.state?.gold).toBe(100);
  const selectors = page.getByRole("group", { name: "Campaign commanders" });
  await expect(selectors.getByRole("button").last()).toHaveAttribute("aria-pressed", "true");
  await expect(review).toHaveCount(0);
  const plan = save.state!.bridges![save.state!.starter];
  expect(plan.available).toBe(true);
  expect(plan.spells).toBeGreaterThan(0);
  expect(plan.spells).toBeLessThanOrEqual(4);
  expect(plan.lands).toBeGreaterThan(0);
  const retained = 99 - plan.lands - plan.spells;
  await expect(page.getByText("Keep " + retained + " of the 99 library cards", { exact: false })).toBeVisible();
  await expect(page.getByText(/· Siege loadout/)).toBeVisible({ timeout: 90000 });
  await page.getByRole("button", { name: "Use Field loadout" }).click();
  await expect(page.getByText(/· Field loadout/)).toBeVisible({ timeout: 90000 });
  await page.getByRole("button", { name: "Use Siege loadout" }).click();
  await expect(page.getByText(/· Siege loadout/)).toBeVisible({ timeout: 90000 });
  await expect(page.getByRole("button", { name: "Use Field loadout" })).toBeEnabled();
  await selectors.getByRole("button").first().click();
  await expect(selectors.getByRole("button").first()).toHaveAttribute("aria-pressed", "true", { timeout: 90000 });
  await expect(page.getByText("Sram, Senior Edificer · Field loadout")).toBeVisible();
  await page.reload();
  await selectors.getByRole("button").last().click();
  await expect(page.getByText(/· Siege loadout/)).toBeVisible({ timeout: 90000 });
  await expect(page.getByText("100 gold", { exact: true })).toBeVisible();
  expect(actions).toEqual(["recruit", "lead", "lead"]);
  await capture(page, "allied-loadout");
}

// Exercise the presentation of an earned result independently of the rules runner.
// Every response after entry is isolated here. This fixture never records a match outcome.
test("Campaign scripted views · pack, claim and assisted finale", async ({ page }) => {
  test.skip(process.env.MTG_CAMPAIGN_LIVE !== "1", "Requires the pinned card database");
  test.setTimeout(180000);
  const response = page.waitForResponse(r => r.url().endsWith("/api/v1/campaign") && r.request().method() === "POST");
  await begin(page);
  const save: CampaignSave = await (await response).json();
  const catalog: Catalog = await (await page.request.get("/api/v1/campaign/catalog")).json();
  const state = save.state!;
  const compatible = catalog.starters[state.starter].compatible.filter(id => !state.collection[id]).slice(0, 22);
  const cards = compatible.slice(0, 5).map(id => ({ id, new: true, compatible: true, converted: 0 }));
  for (const card of cards) state.collection[card.id] = 1;
  const result: Receipt = {
    id: "scripted", title: state.choices[0].title, outcome: "win", kind: "defense", town: state.choices[0].town,
    step: 1, gold: 60, packs: ["earned"], doctrines: [], changes: [], assisted: false,
  };
  state.history = [result];
  state.last_result = result;
  state.gold += result.gold;
  state.packs = [{ id: "earned", kind: "defense", cards, focus: "balanced", presented: false, shortfall: 0, seal: null }];
  const writes: string[] = [];
  await page.route("**/api/v1/campaign", async route => {
    if (route.request().method() === "POST") {
      const { action, revision, campaign_id } = route.request().postDataJSON();
      expect(revision).toBe(save.revision);
      expect(campaign_id).toBe(save.campaign_id);
      writes.push(action.op);
      if (action.op === "present") {
        const next = state.packs.find(pack => !pack.presented);
        expect(action.id).toBe(next?.id);
        next!.presented = true;
      } else if (action.op === "claim") {
        expect(action.id).toBe(state.pending?.id);
        expect(action.cards).toHaveLength(state.pending!.count);
        state.pending = null;
        for (const id of action.cards) state.collection[id] = 1;
      } else if (action.op === "commit") {
        expect(action).toEqual({ op: "commit", choice_id: "boss", assisted: true });
        save.status = "committed";
        state.active = { ...state.boss, assisted: true, doctrines: [] };
      } else throw new Error("Unexpected operation " + action.op);
      save.revision++;
    }
    await route.fulfill({ json: save });
  });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.reload();
  await page.getByRole("button", { name: "Show cards now" }).click();
  await expect(page.getByRole("list", { name: "Cards in this pack" }).getByRole("listitem")).toHaveCount(5);
  const prints = "[data-pack-view='revealed'] .ember-print img";
  await page.waitForFunction(selector => Array.from(document.querySelectorAll<HTMLImageElement>(selector))
    .every(image => image.complete), prints, { timeout: 6000 }).catch(() => {});
  const loaded = await page.locator(prints).evaluateAll(rows => rows.filter(img => (img as HTMLImageElement).naturalWidth).length);
  test.info().annotations.push({ type: "loaded card prints", description: String(loaded) });
  await capture(page, "earned-pack");
  await page.getByRole("button", { name: "Edit deck" }).click();
  await expect(page.getByRole("complementary", { name: "Owned reserves" })).toContainText(catalog.cards[cards[0].id].name);
  await page.getByRole("navigation", { name: "Campaign" }).getByRole("button", { name: /^Rewards/ }).click();
  await page.getByRole("button", { name: "Replay opening", exact: true }).click();
  await expect(page.getByText(/Replay only/)).toBeVisible();
  await page.getByRole("button", { name: "Show cards now" }).click();
  await page.getByRole("button", { name: "Continue", exact: true }).click();
  await expect(page.getByRole("button", { name: "Replay opening", exact: true })).toBeEnabled();
  expect(writes).toEqual(["present"]);
  state.pending = { id: "liberated", kind: "liberation", count: 2, options: compatible.slice(5) };
  await page.reload();
  const claim = page.getByRole("button", { name: "Claim cards" });
  await expect(claim).toBeDisabled();
  await page.getByRole("button", { name: /^Select / }).first().click();
  await expect(claim).toBeDisabled();
  await page.getByRole("button", { name: /^Select / }).nth(1).click();
  await capture(page, "claim");
  await claim.click();
  await expect(claim).toHaveCount(0);
  state.phase = "boss";
  state.step = 7;
  state.boss.doctrines = Object.keys(state.towns);
  for (const town of Object.values(state.towns)) town.occupied = true;
  state.choices = [state.boss];
  await page.reload();
  await page.getByRole("button", { name: /Review siege/ }).click();
  await page.getByLabel(/Assisted siege/).check();
  await expect(page.getByRole("dialog")).toContainText("removes all occupation upgrades");
  await capture(page, "assistance");
  await fit(page, 320, "assistance-narrow");
  await page.getByRole("button", { name: "Start assisted siege" }).click();
  await expect(page.getByRole("button", { name: "Resume duel" })).toBeVisible();
  expect(writes).toEqual(["present", "claim", "commit"]);

  // A second scripted response supplies a settled assisted clear. Loading it
  // requires two separate presentations and one distinct signature choice.
  state.active = null;
  state.phase = "complete";
  state.complete = state.assisted = true;
  state.choices = [];
  state.secured = [catalog.chapter];
  save.status = "complete";
  save.revision++;
  for (const town of Object.values(state.towns)) town.occupied = false;
  state.last_result = { ...result, id: "clear", title: state.boss.title, kind: "boss", town: null,
    gold: 120, packs: ["siege-1", "siege-2"], assisted: true, step: 7 };
  state.history.push(state.last_result);
  state.gold += 120;
  for (const [i, id] of state.last_result.packs.entries()) {
    const grants = compatible.slice(9 + i * 5, 14 + i * 5).map(card => ({ id: card, new: true, compatible: true, converted: 0 }));
    for (const grant of grants) state.collection[grant.id] = 1;
    state.packs.push({ ...state.packs[0], kind: "boss", id, cards: grants, presented: false });
  }
  state.pending = { id: "signature", kind: "signature", count: 1, options: compatible.slice(19) };
  await page.setViewportSize({ width: 1280, height: 800 });
  await page.reload();
  for (let i = 0; i < 2; i++) {
    await page.getByRole("button", { name: "Show cards now" }).click();
    await page.getByRole("button", { name: "Continue", exact: true }).click();
    await expect.poll(() => state.packs.filter(pack => pack.presented).length).toBe(i + 2);
  }
  await page.getByRole("button", { name: /^Select / }).first().click();
  await claim.click();
  await expect(claim).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole("heading", { name: "The frontier stands" })).toBeVisible();
  await expect(page.getByText("Assisted victory")).toBeVisible();
  await expect(page.getByText("240 gold", { exact: true })).toBeVisible();
  expect(writes).toEqual(["present", "claim", "commit", "present", "present", "claim"]);
  await capture(page, "scripted-ending");
});

test("Campaign live · recover a lost purchase response and keep loadouts independent", async ({ page }) => {
  test.skip(process.env.MTG_CAMPAIGN_LIVE !== "1", "Requires the pinned card database");
  test.setTimeout(200000);
  await begin(page, "Talrand, Sky Summoner");
  const nav = page.getByRole("navigation", { name: "Campaign" });
  await nav.getByRole("button", { name: "Shop" }).click();
  let buys = 0;
  await page.route("**/api/v1/campaign", async route => {
    const request = route.request();
    if (request.method() !== "POST" || request.postDataJSON().action.op !== "buy") return route.continue();
    buys++;
    const bought = await route.fetch();
    expect(bought.ok()).toBeTruthy();
    await route.fulfill({ status: 409, json: { detail: "Simulated conflict after another purchase" } });
  });
  await page.getByRole("button", { name: /40 gold/ }).first().click();
  await page.getByRole("button", { name: "Buy for 40 gold" }).click();
  await expect(page.getByRole("alert")).toContainText("latest save");
  await expect(page.getByText("20 gold", { exact: true })).toBeVisible();
  expect(buys).toBe(1);
  await nav.getByRole("button", { name: "Deck", exact: true }).click();
  const name = page.getByLabel("Deck name");
  const starterName = await name.inputValue();
  const reserves = page.getByRole("complementary", { name: "Owned reserves" });
  const compare = reserves.getByRole("button", { name: /^Compare / }).first();
  // Show the owned cards ahead of free basics. Another Island has no different land in this deck.
  await expect(compare).not.toHaveAccessibleName(/^Compare (Island|Wastes)$/);
  await compare.click();
  await page.getByRole("dialog").getByRole("button", { name: /^Compare with / }).first().click();
  await page.getByRole("button", { name: "Swap cards" }).click();
  await page.locator('[data-deck-entry="1"]').first().click();
  await page.getByLabel("Mark flexible").check();
  await name.fill("River crossing");
  await page.getByLabel("Save to").selectOption("Siege");
  page.once("dialog", dialog => dialog.accept());
  await page.getByRole("button", { name: "Save & use Siege" }).click();
  await expect(page.getByText("Active loadout · Siege")).toBeVisible({ timeout: 90000 });
  await expect(page.getByText("Flexible", { exact: true }).first()).toBeVisible();
  const slots = page.getByRole("group", { name: "Active loadout" });
  await slots.getByRole("button", { name: "Field" }).click();
  await expect(name).toHaveValue(starterName, { timeout: 45000 });
  await slots.getByRole("button", { name: "Siege" }).click();
  await expect(name).toHaveValue("River crossing", { timeout: 45000 });
  await page.getByRole("button", { name: "Restore starter" }).click();
  await page.getByRole("button", { name: "Restore Siege" }).click();
  await expect(name).toHaveValue(starterName, { timeout: 45000 });
  await expect(page.getByText("20 gold", { exact: true })).toBeVisible();
});
