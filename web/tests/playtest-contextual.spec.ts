import { expect, test, type ElementHandle, type Page } from "@playwright/test";
import path from "node:path";
import { viewRevision } from "./support/progress.ts";
import { boardCard, castOffer, clickMove, driveTo, evidence, startPlaytestPod } from "./support/playtest.ts";
import { captureRealZoom, zoomContext } from "./support/browserZoom.ts";

const mishra = "Mishra, Eminent One";
const yargle = "Yargle and Multani";
const plainDeck = { commander: yargle, cards: "99 Swamp" };

async function cast(pages: readonly Page[], page: Page, name: string, info: Parameters<typeof driveTo>[2]) {
  const action = castOffer(page, name);
  await driveTo(pages, action, info, `Cast ${name}`);
  const revision = await viewRevision(page);
  await action.click();
  const dialog = page.getByTestId("choice-dialog");
  await expect.poll(async () => (await viewRevision(page)) > revision || await dialog.isVisible()).toBe(true);
  if (await dialog.isVisible()) await clickMove(page, dialog.getByTestId("submit-choice"));
}

async function playLand(pages: readonly Page[], page: Page, name: string, info: Parameters<typeof driveTo>[2]) {
  const action = page.getByTestId("decision-panel").locator('[data-testid^="action-play-land:"]').filter({ hasText: name }).first();
  await driveTo(pages, action, info, `Play ${name}`);
  await clickMove(page, action);
}

test("@browser-rules @mana-action contextual Solemn decision and repeated-name search", async ({ browser }, info) => {
  test.setTimeout(300_000);
  const { contexts, pages } = await startPlaytestPod(browser, [
    { commander: mishra, cards: [
      "1 Sol Ring", "1 Dark Ritual", "1 Solemn Simulacrum",
      "4 Swamp (brc) 33", "4 Swamp (m21) 268", "2 Swamp (brc) 33",
      "18 Relentless Rats", "5 Mountain (brc) 35", "11 Relentless Rats",
      "3 Mountain (brc) 36", "49 Relentless Rats",
    ].join("\n") },
    plainDeck, plainDeck, plainDeck,
  ], 6710);
  const [host, ...opponents] = pages;
  try {
    await playLand(pages, host, "Swamp", info);
    await cast(pages, host, "Dark Ritual", info);
    await cast(pages, host, "Sol Ring", info);
    await cast(pages, host, "Solemn Simulacrum", info);
    const optional = host.getByRole("form", { name: "Search for a basic land?" });
    const search = optional.getByRole("button", { name: "Search", exact: true });
    await driveTo(pages, search, info, "Resolve Solemn’s optional trigger");
    await expect(optional).toContainText("Solemn Simulacrum");
    await expect(optional).toContainText("enters the battlefield tapped");
    await expect(optional.getByRole("button", { name: "Decline" })).toBeVisible();
    await evidence(host, info, "solemn-optional-search");
    const opposingImageRequests: string[] = [];
    for (const page of opponents) page.on("request", (request) => {
      if (new URL(request.url()).pathname.endsWith("/image")) opposingImageRequests.push(request.url());
    });
    await clickMove(host, search);

    const choices = host.getByRole("form", { name: "Choose a basic land" });
    await expect(choices.getByRole("button", { name: "Find no card" })).toBeVisible();
    const collection = choices.locator(".card-choice-options");
    const previous = choices.getByRole("button", { name: "Previous Search results page" });
    const next = choices.getByRole("button", { name: "Next Search results page" });
    async function pageBack() {
      while (await previous.isVisible() && await previous.getAttribute("aria-disabled") !== "true") await previous.click();
    }
    async function searchOnPages(name: RegExp) {
      await pageBack();
      const tile = choices.getByRole("button", { name }).first();
      while (!await tile.isVisible() && await next.isVisible() && await next.getAttribute("aria-disabled") !== "true") {
        await next.click();
      }
      await expect(tile).toBeVisible();
      return tile;
    }
    const names = new Set<string | null>();
    for (let page = 0; page < 14; page++) {
      for (const title of await collection.getByRole("button").evaluateAll((buttons) =>
        buttons.map((button) => button.getAttribute("aria-label")))) names.add(title);
      if (!await next.isVisible() || await next.getAttribute("aria-disabled") === "true") break;
      await next.click();
    }
    expect([...names].filter((name) => name?.startsWith("Swamp, Copy"))).toHaveLength(8);
    expect([...names].filter((name) => name?.startsWith("Mountain, Copy"))).toHaveLength(6);
    const selected = await searchOnPages(/^Swamp, Copy 2 of 8/);
    const identity = await selected.getAttribute("data-testid");
    expect(identity).toBeTruthy();
    for (const page of opponents) await expect(page.getByTestId(identity!)).toHaveCount(0);
    await selected.hover();
    await expect(choices.locator(".card-choice-preview")).toContainText("Swamp");
    const printingImages: (string | null)[] = [];
    let previousArt: ElementHandle | null = null;
    for (const edition of [/BRC #33/, /M21 #268/]) {
      const print = await searchOnPages(new RegExp(`^Swamp.*${edition.source}`));
      await print.hover();
      await expect(choices.locator(".card-choice-preview")).toContainText(edition);
      if (process.env.QUORUNE_TEST_LIVE_ART === "1") {
        const image = choices.locator(".card-choice-preview .inspector-art img");
        await expect.poll(() => image.evaluate((item: HTMLImageElement) => item.naturalWidth)).toBeGreaterThan(0);
        if (previousArt) expect(await previousArt.evaluate((item) => item.isConnected)).toBe(false);
        previousArt = await image.elementHandle();
        printingImages.push(await image.getAttribute("src"));
      }
    }
    if (printingImages.length) expect(printingImages[0]).not.toEqual(printingImages[1]);
    expect(opposingImageRequests.some((url) => {
      const params = new URL(url).searchParams;
      return params.get("edition") === "brc" && ["35", "36"].includes(params.get("collector") ?? "");
    })).toBe(false);
    await searchOnPages(/^Swamp, Copy 2 of 8/);
    await selected.click();
    await expect(selected).toHaveAttribute("aria-pressed", "true");
    await expect(choices).toContainText("1 selected");
    const confirm = choices.getByRole("button", { name: "Put onto battlefield" });
    await expect(confirm).toBeInViewport({ ratio: 1 });
    await evidence(host, info, "solemn-visual-search-repeated-basics");
    await clickMove(host, confirm);
    const swamp = boardCard(host, "Swamp");
    await expect(swamp).toBeVisible();
    await expect(swamp).toHaveAttribute("data-tapped", "true");
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});

test("@browser-rules @mana-action declining Solemn's search still leaves a distinct optional death draw", async ({ browser }, info) => {
  test.setTimeout(360_000);
  const { contexts, pages } = await startPlaytestPod(browser, [
    { commander: mishra, cards: "1 Sol Ring\n1 Dark Ritual\n1 Solemn Simulacrum\n96 Swamp" },
    { commander: yargle, cards: "20 Swamp\n1 Murder\n32 Swamp\n1 Dark Ritual\n45 Swamp" },
    plainDeck, plainDeck,
  ], 6710);
  const [host, opponent] = pages;
  try {
    await playLand(pages, host, "Swamp", info);
    await cast(pages, host, "Dark Ritual", info);
    await cast(pages, host, "Sol Ring", info);
    await cast(pages, host, "Solemn Simulacrum", info);
    const offer = host.getByRole("form", { name: "Search for a basic land?" });
    const decline = offer.getByRole("button", { name: "Decline", exact: true });
    await driveTo(pages, decline, info, "Solemn’s optional entry search");
    await clickMove(host, decline);
    await expect(host.getByRole("form", { name: "Choose a basic land" })).toHaveCount(0);
    await expect(boardCard(host, "Swamp")).toHaveCount(1);
    await playLand(pages, opponent, "Swamp", info);
    await cast(pages, opponent, "Dark Ritual", info);
    const murder = castOffer(opponent, "Murder");
    await driveTo(pages, murder, info, "Offer Murder to the active opponent");
    await opponent.getByTestId("auto-mana-toggle").click();
    await expect(opponent.getByTestId("auto-mana-toggle")).toHaveAttribute("aria-pressed", "false");
    const solemn = opponent.getByTestId("player-A").locator(".battlefield .card-tile").filter({ hasText: "Solemn Simulacrum" });
    const ref = await solemn.getAttribute("data-card-ref");
    await murder.click();
    const draft = opponent.getByTestId("public-action-draft");
    if (await draft.isVisible()) await solemn.click();
    else await opponent.getByTestId(`choice-target-${ref}`).check();
    await clickMove(opponent, opponent.getByTestId("submit-choice"));
    const draw = host.getByRole("form", { name: "Draw a card?" });
    const accept = draw.getByRole("button", { name: "Draw", exact: true });
    await driveTo(pages, accept, info, "Resolve Solemn’s optional death draw");
    await expect(draw).toContainText("Solemn Simulacrum");
    await expect(draw.getByRole("button", { name: "Decline", exact: true })).toBeVisible();
    const handBefore = await host.getByTestId("own-hand").locator(".card-tile").count();
    await evidence(host, info, "solemn-optional-death-draw");
    await clickMove(host, accept);
    await expect(host.getByTestId("own-hand").locator(".card-tile")).toHaveCount(handBefore + 1);
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});

type CombatTrace = { color: string; origin: { x: number; y: number } };
async function observeCombatArrows(page: Page) {
  const artwork = process.env.QUORUNE_COMBAT_ART_FIXTURES;
  if (artwork) {
    await page.route((url) => {
      const [, api, version, cards, ref, action] = url.pathname.split("/");
      return api === "api" && version === "v1" && cards === "cards" && action === "image"
        && ["30997b43", "75336d52", "7663ac7c"].includes(ref);
    }, async (route) => {
      const ref = new URL(route.request().url()).pathname.split("/")[4];
      await route.fulfill({ path: path.join(artwork, ref + ".jpg"), contentType: "image/jpeg" });
    });
  }
  await page.addInitScript(() => {
    const trace = new WeakMap<CanvasRenderingContext2D, { x: number; y: number }>();
    const ctx = CanvasRenderingContext2D.prototype;
    const { moveTo, stroke, clearRect } = ctx;
    const state = window as Window & { combatTrace?: CombatTrace[] };
    ctx.moveTo = function (x, y) {
      trace.set(this, { x, y });
      return moveTo.call(this, x, y);
    };
    ctx.clearRect = function (...args: Parameters<CanvasRenderingContext2D["clearRect"]>) {
      if (this.canvas.classList.contains("target-arrow-layer")) state.combatTrace = [];
      return clearRect.apply(this, args);
    };
    ctx.stroke = function (...args: Parameters<CanvasRenderingContext2D["stroke"]>) {
      const origin = trace.get(this);
      if (origin && typeof this.strokeStyle === "string" && this.canvas.classList.contains("target-arrow-layer")) {
        state.combatTrace?.push({ color: this.strokeStyle, origin });
      }
      return stroke.apply(this, args);
    };
  });
}
async function arrowStartsNear(page: Page, card: ReturnType<typeof boardCard>, color: string) {
  await expect.poll(async () => {
    const rect = await card.boundingBox();
    if (!rect) return false;
    return page.evaluate(({ color, rect }) => {
      const state = window as Window & { combatTrace?: CombatTrace[] };
      return Boolean(state.combatTrace?.some(({ color: stroke, origin }) =>
        stroke.toLowerCase() === color && origin.x >= rect.x - 8 && origin.x <= rect.x + rect.width + 8
        && origin.y >= rect.y - 8 && origin.y <= rect.y + rect.height + 8));
    }, { color, rect });
  }).toBe(true);
}

test("@browser-rules @combat two distinct blockers group under the same attacker", async ({ browser }, info) => {
  test.setTimeout(360_000);
  const { contexts, pages } = await startPlaytestPod(browser, [
    { commander: yargle, cards: "1 Ornithopter\n1 Memnite\n97 Swamp" },
    { commander: mishra, cards: "1 Raging Goblin\n98 Mountain" },
    plainDeck, plainDeck,
  ], 2064, undefined, await zoomContext(browser, info), observeCombatArrows, undefined,
  ["/", "/", "/tabletop", "/"], undefined, clickMove, "quiet");
  const [host, attacker, meridianObserver] = pages;
  try {
    await cast(pages, host, "Ornithopter", info);
    await cast(pages, host, "Memnite", info);
    await expect(boardCard(host, "Memnite")).toBeVisible();
    const layout = await host.evaluate(() => ({
      width: innerWidth, height: innerHeight,
      scrollHeight: document.documentElement.scrollHeight,
      seats: [...document.querySelectorAll(".player-board")].map((row) => row.getBoundingClientRect().toJSON()),
    }));
    expect([layout.width, layout.height]).toEqual([1366, 650]);
    expect(layout.scrollHeight).toBe(layout.height);
    expect(layout.seats).toHaveLength(4);
    expect(layout.seats[3].width).toBeGreaterThan(layout.seats[0].width * 2);
    expect(layout.seats[0].y).toBe(layout.seats[1].y);
    expect(layout.seats[1].y).toBe(layout.seats[2].y);
    await expect(boardCard(host, "Ornithopter").getByTestId("card-current-stats")).toHaveText("0/2");
    await boardCard(host, "Ornithopter").hover();
    await expect(host.getByTestId("hover-card-preview")).toContainText("Current 0/2");
    await evidence(host, info, "populated-table-and-hover-preview");
    await captureRealZoom(host, info);
    await host.getByRole("button", { name: "Arrange", exact: true }).click();
    let layoutCommands = 0;
    const countCommands = (request: { method(): string; url(): string }) => {
      if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/commands")) layoutCommands++;
    };
    host.on("request", countCommands);
    await host.getByRole("button", { name: "Move Memnite earlier" }).click();
    await expect(host.getByTestId("own-battlefield").locator(".card-tile").first()).toContainText("Memnite");
    await host.getByRole("button", { name: "Reset layout" }).click();
    await host.getByRole("button", { name: "Done arranging" }).click();
    host.off("request", countCommands);
    expect(layoutCommands).toBe(0);
    await playLand(pages, attacker, "Mountain", info);
    await cast(pages, attacker, "Raging Goblin", info);
    const stops = attacker.locator("details.priority-controls");
    await stops.locator("summary").click();
    const secondMain = stops.getByRole("button", { name: "Second main phase", exact: true });
    await secondMain.click({ timeout: 10_000 });
    await expect(secondMain).toHaveAttribute("aria-pressed", "true");
    await expect(stops.getByText("Syncing priority stops…", { exact: true })).toHaveCount(0);
    await stops.locator("summary").click();
    const attack = attacker.getByRole("form", { name: "Declare attackers" });
    const goblin = attacker.getByRole("button", { name: "Stage attacker Raging Goblin", exact: true });
    await driveTo(pages, goblin, info, "Reach the attacking seat's declaration");
    await goblin.dragTo(attacker.getByTestId("player-A").locator("header"));
    await expect(goblin).toHaveAttribute("data-staged-attack", "true");
    await expect(attacker.getByText("No server-authorized action is available for this card in the current decision window.")).toHaveCount(0);
    await expect(goblin).toHaveAttribute("data-tapped", "false");
    await expect(goblin).toHaveAccessibleDescription(/Staged to attack Seat A/);
    await expect(attacker.getByTestId("target-arrow-layer")).toHaveAttribute("data-staged-combat-arrow-count", "1");
    await arrowStartsNear(attacker, boardCard(attacker, "Raging Goblin"), "#acc9ff");
    if (process.env.QUORUNE_COMBAT_ART_FIXTURES) {
      await expect.poll(() => boardCard(attacker, "Raging Goblin").locator("img").first()
        .evaluate((image: HTMLImageElement) => image.complete && image.naturalWidth > 0)).toBe(true);
    }
    await evidence(attacker, info, "attack-staged-to-seat-a");
    await clickMove(attacker, attack.getByRole("button", { name: "Declare 1 attacker", exact: true }));

    const block = host.getByRole("form", { name: "Select blockers" });
    const ornithopter = block.getByRole("button", { name: "Select Ornithopter" });
    const memnite = block.getByRole("button", { name: "Select Memnite" });
    const incoming = block.getByRole("button", { name: "Assign to Raging Goblin" });
    const group = block.locator(".combat-connections");
    await driveTo(pages, ornithopter, info, "Reach the defending seat's declaration");
    await expect(block).toContainText("Defending seat A");
    await expect(block.getByRole("button", { name: "Confirm no blockers", exact: true })).toBeVisible();
    await expect(block.locator("[data-blocked=false]")).toContainText("Unblocked");
    await expect(host.getByTestId("target-arrow-layer")).toHaveAttribute("data-attack-arrow-count", "1");
    await expect(attacker.getByTestId("target-arrow-layer")).toHaveAttribute("data-attack-arrow-count", "1");
    const publicAttacker = host.getByTestId("player-B").locator(".battlefield .card-tile")
      .filter({ has: host.getByText("Raging Goblin", { exact: true }) });
    await arrowStartsNear(host, publicAttacker, "#acc9ff");
    await expect(ornithopter.getByText("Flying", { exact: true })).toBeVisible();
    await ornithopter.click();
    await incoming.click();
    const expandBlock = block.getByRole("button", { name: "Expand choice", exact: true });
    if (await expandBlock.isVisible()) await expandBlock.click();
    await expect(block.getByRole("button", { name: "Return to table", exact: true })).toBeVisible();
    await expect(group).toContainText("Ornithopter");
    await expect(host.getByTestId("target-arrow-layer")).toHaveAttribute("data-block-arrow-count", "1");
    await expect(attacker.getByTestId("target-arrow-layer")).toHaveAttribute("data-block-arrow-count", "0");
    await arrowStartsNear(host, boardCard(host, "Ornithopter"), "#9fe6b8");
    const bank = block.getByRole("group", { name: "Eligible blockers", exact: true });
    async function revealBlocker(button: typeof memnite) {
      if (!(await button.isVisible())) {
        const next = bank.getByRole("button", { name: "Next Eligible blockers page" });
        if (await next.isVisible() && await next.isEnabled()) await next.click();
        else await bank.getByRole("button", { name: "Previous Eligible blockers page" }).click();
      }
      await expect(button).toBeVisible();
    }
    await revealBlocker(memnite);
    await memnite.dragTo(incoming, { timeout: 15_000 });
    await expect(group.getByRole("button")).toHaveCount(2);
    await expect(block.locator("[data-blocked=true]")).toContainText("Blocked");
    await group.getByRole("button", { name: /Remove Memnite/ }).click();
    await expect(group.getByRole("button")).toHaveCount(1);
    const revision = await viewRevision(host);
    await block.getByRole("button", { name: "Clear assignments" }).click();
    await expect(group).toHaveCount(0);
    expect(await viewRevision(host)).toBe(revision);
    await revealBlocker(ornithopter);
    await ornithopter.click();
    await incoming.click();
    await revealBlocker(memnite);
    await memnite.click();
    await incoming.click();
    await expect(group.getByRole("button")).toHaveCount(2);
    await evidence(host, info, "two-blockers-one-attacker");
    await clickMove(host, block.getByRole("button", { name: "Confirm blockers" }));
    await expect(host.getByTestId("target-arrow-layer")).toHaveAttribute("data-block-arrow-count", "2");
    await expect(attacker.getByTestId("target-arrow-layer")).toHaveAttribute("data-block-arrow-count", "2");
    const flyer = boardCard(host, "Ornithopter");
    const marked = flyer.locator("span[hidden]").filter({ hasText: /\b1 damage marked\b/ });
    const choice = attacker.locator('[data-testid="decision-panel"][data-decision-kind="combat.damage"]')
      .getByTestId("contextual-decision");
    const commit = choice.getByTestId("submit-choice");
    await expect(commit).toBeEnabled();
    const source = choice.locator(".damage-source").filter({ hasText: "Raging Goblin" });
    const assigned = source.getByRole("status");
    const ornithopterDamage = source.getByRole("spinbutton", { name: "Ornithopter" });
    const memniteDamage = source.getByRole("spinbutton", { name: "Memnite" });
    await ornithopterDamage.fill("0");
    await memniteDamage.fill("0");
    await expect(assigned).toHaveText("0 assigned · 1 remaining");
    await ornithopterDamage.fill("1");
    await memniteDamage.fill("1");
    await expect(assigned).toHaveText("2 assigned · 1 over the limit");
    await memniteDamage.fill("0");
    await expect(assigned).toHaveText("1 assigned · 0 remaining");
    await evidence(attacker, info, "combat-damage-assigned-and-remaining");

    const opposingFlyer = meridianObserver.getByTestId("battlefield-A")
      .getByRole("button", { name: /^Inspect Ornithopter/ });
    const meridianPreview = meridianObserver.getByTestId("hover-card-preview");
    const meridianViewer = meridianObserver.getByTestId("card-inspector");
    // In 3D, the visible scene owns pointer hits. The semantic overlay
    // supplies the matching CSS-pixel bounds and the keyboard target.
    const opposingBounds = await opposingFlyer.boundingBox({ timeout: 30_000 });
    expect(opposingBounds).not.toBeNull();
    await meridianObserver.mouse.move(opposingBounds!.x + opposingBounds!.width / 2,
      opposingBounds!.y + opposingBounds!.height / 2);
    await expect(meridianPreview).toContainText("Current 0/2");
    await expect(meridianViewer).toContainText("Current 0/2");

    // Observe the damage before passing the postcombat main and cleanup.
    await clickMove(attacker, commit);
    await expect(attacker.getByTestId("action-pass")).toBeEnabled();
    const damageRevision = await viewRevision(attacker);
    await expect(marked).toHaveCount(1);
    await expect(flyer).toHaveAccessibleDescription(/Current power and toughness 0\/2, 1 damage marked/);
    await expect(flyer.locator(".battlefield-card-footer")).toHaveText("0/2");
    await expect(flyer.getByTestId("card-current-stats")).toHaveText("0/2");
    await flyer.hover();
    await expect(host.getByTestId("hover-card-preview")).toContainText("Current 0/2");
    await expect(host.getByTestId("hover-card-preview")).toContainText("−1 combat · B");
    await expect(opposingFlyer).toHaveAttribute("data-marked-damage", "1");
    await expect(meridianPreview).toContainText("−1 combat · B");
    await expect(meridianViewer).toContainText("−1 combat · B");
    expect(await viewRevision(attacker)).toBe(damageRevision);
    await evidence(meridianObserver, info, "meridian-marked-damage-with-current-stats");

    await clickMove(attacker, attacker.getByTestId("action-pass"));
    await expect(marked).toHaveCount(0);
    await expect(meridianPreview).toContainText("Current 0/2");
    await expect(meridianPreview.getByText("−1 combat · B")).toHaveCount(0);
    await expect(meridianViewer.getByText("−1 combat · B")).toHaveCount(0);
    await expect(flyer.getByTestId("card-current-stats")).toHaveText("0/2");
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});
