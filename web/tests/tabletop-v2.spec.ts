import { serveOfflinePrints } from "./support/offlinePrints.ts";
import { createHash } from "node:crypto";
import { expect, test, type Locator, type Page, type TestInfo } from "@playwright/test";
import { clickMove, driveTo, pressMove, projectedPacket, projectedState, startPlaytestPod, startRulesPod } from "./support/playtest.ts";
import { viewRevision } from "./support/progress.ts";

const showcase = "/tabletop-showcase?showcase=1";

async function capture(page: Page, info: TestInfo, name: string) {
  const evidence = process.env.MTG_TABLETOP_EVIDENCE_DIR;
  if (!evidence) return;
  const viewport = page.viewportSize()!;
  await page.screenshot({
    path: `${evidence}/${info.project.name}-${viewport.width}x${viewport.height}-${name}.png`,
    animations: "disabled",
  });
}

for (const { width, height } of [{ width: 1366, height: 768 }, { width: 1920, height: 1080 }]) {
  test(`@browser-lifecycle @T01 handles the sample table and its stable fan at ${width}×${height}`, async ({ page }, info) => {
    await page.setViewportSize({ width, height });
    const commands: string[] = [];
    const sockets: string[] = [];
    page.on("request", request => {
      if (new URL(request.url()).pathname.startsWith("/api/")) commands.push(request.method());
    });
    page.on("websocket", socket => {
      if (new URL(socket.url()).pathname.startsWith("/api/")) sockets.push(socket.url());
    });
    await page.goto(showcase);

    await expect(page.getByText("Sample table · no server", { exact: true })).toBeVisible();
    await page.getByText("Sample options", { exact: true }).click();
    const field = page.getByRole("main", { name: "Null Priority sample table" });
    const pass = page.getByRole("button", { name: "Pass priority", exact: true });
    const slots = field.getByRole("group", { name: "Hand and playable offers" }).getByRole("button");
    const raised = field.locator("[data-fan-entry][data-raised]");
    await expect(slots).toHaveCount(9);
    await expect(field.locator("button[aria-label^='Seat '][aria-label*=', ']")).toHaveCount(16);
    await expect(field.getByText("7 in hand + 2 offers", { exact: true })).toBeVisible();
    await expect(pass).toBeInViewport();
    const singleCommander = field.getByRole("button", { name: "Seat B Command, 1" });
    await expect(singleCommander).toBeVisible();
    await expect(singleCommander.locator("[data-zone-count]")).toHaveCount(0);
    const pairCommander = field.getByRole("button", { name: "Seat A Command, 2" });
    await expect(pairCommander.locator("[data-zone-count]")).toHaveText("2");
    const fieldCard = field.getByRole("region", { name: "Seat B, Iris" })
      .getByRole("button", { name: "Starling, 2/2", exact: true });
    await expect(fieldCard).toBeVisible();
    await expect(fieldCard).not.toContainText("Starling");
    await expect(fieldCard).toContainText("2/2");
    const vacantSection = field.getByRole("region", { name: "Seat C, Soren" });
    await expect(vacantSection.getByRole("group", { name: "Other permanents" })).toHaveCount(0);
    const emptyExile = vacantSection.getByRole("button", { name: "Seat C Exile, 0" });
    await expect(emptyExile).toBeVisible();
    await expect(emptyExile).toBeDisabled();
    const life = await field.locator('[data-seat="B"] [data-seat-figure]').evaluate(figure => {
      const [avatar, badge] = figure.children;
      return { offset: badge.getBoundingClientRect().top - avatar.getBoundingClientRect().bottom, life: badge.textContent };
    });
    expect(life.life).toBe("32");
    expect(life.offset).toBeGreaterThanOrEqual(-8);
    expect(life.offset).toBeLessThan(2);
    const chip = field.getByRole("group", { name: "2 commander damage from Starling, Seat B" });
    const source = chip.getByText("Starling", { exact: true });
    await expect(chip).toHaveCSS("color", "rgb(147, 196, 255)");
    await expect(source).toBeHidden();
    await chip.hover();
    await expect(source).toBeVisible();
    await page.mouse.move(width - 4, 4);

    for (const seat of ["A", "B", "C", "D"]) {
      const wells = field.getByRole("button", { name: new RegExp(`^Seat ${seat} (Command|Library|Graveyard|Exile)`) });
      const squares = await wells.evaluateAll(buttons => buttons.map(button => {
        const rect = button.getBoundingClientRect();
        return {
          title: button.getAttribute("aria-label")!.split(" ")[2].replace(",", ""),
          x: Math.round(rect.x), y: Math.round(rect.y),
          width: Math.round(rect.width), height: Math.round(rect.height),
          bottomGap: Math.round(button.closest("[data-seat]")!.getBoundingClientRect().bottom - rect.bottom),
        };
      }));
      const expectedZones = ["Exile", "Command", "Library", "Graveyard"];
      expect(squares.map(square => square.title)).toEqual(expectedZones);
      expect(new Set(squares.map(square => [square.width, square.height].join("x"))).size).toBe(1);
      const layout = Object.fromEntries(squares.map(square => [square.title, square]));
      expect(layout.Command.x).toBe(layout.Graveyard.x);
      expect(layout.Library.y).toBe(layout.Graveyard.y);
      expect(layout.Library.x).toBeLessThan(layout.Command.x);
      expect(layout.Command.y).toBeLessThan(layout.Graveyard.y);
      if (layout.Exile) {
        expect(layout.Exile.x).toBe(layout.Library.x);
        expect(layout.Exile.y).toBe(layout.Command.y);
      }
      expect(squares[2].bottomGap).toBeLessThan(19);
    }

    await expect(field.locator("[data-engaged]")).toHaveCount(0);
    const glimpse = await slots.nth(3).evaluate(button => {
      const face = button.firstElementChild!.firstElementChild!.getBoundingClientRect();
      return (innerHeight - face.top) / face.height;
    });
    expect(glimpse).toBeLessThan(0.35);
    await capture(page, info, "ordinary-rest");
    await slots.nth(3).focus();
    await expect(field.locator('[data-engaged="true"]')).toHaveCount(1);
    await expect(raised).toHaveAccessibleName(/Tidecaller.*2 generic mana blue mana/);
    const badges = await raised.evaluate(async button => {
      const tag = button.querySelector(".mana-text")!;
      const paper = tag.parentElement!.parentElement!;
      await new Promise(requestAnimationFrame);
      paper.getBoundingClientRect();
      await Promise.all(paper.getAnimations().map(animation => animation.finished));
      const mana = tag.getBoundingClientRect();
      const face = paper.getBoundingClientRect();
      return { glyphs: button.querySelectorAll(".ms-cost").length, gap: face.top - mana.bottom };
    });
    expect(badges.glyphs).toBe(2);
    expect(badges.gap).toBeGreaterThanOrEqual(0);
    await capture(page, info, "ordinary-lift");
    const inspectButton = field.getByRole("button", { name: "Seat A Command, 2" });
    await inspectButton.click();
    const partners = page.getByRole("dialog", { name: "You · Command" });
    await expect(partners).toBeVisible();
    await expect(partners.getByText("Commander tax +2", { exact: true })).toBeVisible();
    await expect(partners.getByText("Commander tax +0", { exact: true })).toBeVisible();
    await capture(page, info, "partner-chooser");
    await page.keyboard.press("Escape");
    await expect(partners).toBeHidden();
    await expect(inspectButton).toBeFocused();
    const lands = field.getByRole("region", { name: "Seat A, You" }).getByRole("group", { name: "Lands", exact: true });
    const landStack = lands.getByRole("button", { name: /^Inspect \d+ untapped lands$/ }).first();
    await landStack.click();
    const members = page.getByRole("dialog", { name: /^\d+ untapped lands$/ });
    await expect(members).toBeVisible();
    await expect(members.getByRole("listitem")).toHaveCount(2);
    await page.keyboard.press("Escape");
    await expect(members).toBeHidden();

    const crowded = page.getByRole("button", { name: "Crowded field" });
    await crowded.click();
    const support = field.getByRole("region", { name: "Seat A, You" }).getByRole("group", { name: "Other permanents" });
    const tracks = await support.locator("[data-lane-card]").evaluateAll(cards => cards.map(card => Math.round(card.getBoundingClientRect().y)));
    expect(new Set(tracks).size).toBeGreaterThanOrEqual(2);
    const more = support.getByRole("button", { name: "Next Other permanents page" });
    if (await more.count()) {
      const firstTile = await support.locator("[data-lane-card]").first().getAttribute("data-lane-card");
      await more.click();
      await expect(support.locator("[data-lane-card]").first()).not.toHaveAttribute("data-lane-card", firstTile!);
    }
    await expect(pass).toBeInViewport();
    await capture(page, info, "crowded-lanes");
    await crowded.click();

    await page.getByLabel("Physical hand size").selectOption("30");
    await expect.poll(() => slots.count()).toBeGreaterThanOrEqual(width === 1366 ? 9 : 15);
    expect(await slots.count()).toBeLessThan(32);
    await expect(field.getByText("30 in hand + 2 offers", { exact: true })).toBeVisible();
    const centers = await slots.evaluateAll(buttons => buttons.map(button => {
      const rect = button.getBoundingClientRect();
      return { x: rect.x + rect.width / 2, id: button.getAttribute("data-fan-entry") };
    }));
    for (const { x, id } of [...centers, ...centers.toReversed()]) {
      await page.mouse.move(x, height - 44);
      await expect(raised).toHaveAttribute("data-fan-entry", id!);
    }

    // Sweep into the enlarged face without touching another resting slot.
    const first = centers[0];
    const { box, layoutBefore } = await raised.evaluate(async button => {
      const surface = button.firstElementChild!.firstElementChild!;
      await new Promise(requestAnimationFrame);
      await Promise.all(surface.getAnimations().map(animation => animation.finished));
      return { box: surface.getBoundingClientRect().toJSON(), layoutBefore: button.getBoundingClientRect().toJSON() };
    });
    await page.mouse.move(first.x, box.y + box.height * 0.54, { steps: 10 });
    await expect(raised).toHaveAttribute("data-fan-entry", first.id!);
    expect(await raised.evaluate(button => button.getBoundingClientRect().toJSON())).toEqual(layoutBefore);
    const rail = await page.getByRole("complementary", { name: "Table controls" }).boundingBox();
    const stops = (await field.getByRole("button", { name: "Priority stops", exact: true }).boundingBox())!;
    expect(box.x + box.width).toBeLessThanOrEqual(stops.x);
    expect(stops.x + stops.width).toBeLessThanOrEqual(rail!.x);
    expect(stops.y + stops.height).toBeGreaterThan(height - 14);
    expect(box.y + box.height).toBeLessThanOrEqual(height - 23);
    await capture(page, info, "long-hand-lift");

    await slots.first().focus();
    await page.keyboard.press("End");
    await expect(raised).toHaveAccessibleName(/32 of 32$/);
    await expect(raised).toBeFocused();
    await expect(slots.locator("xpath=self::button[@tabindex='0']")).toHaveCount(1);
    await page.keyboard.press("Home");
    await expect(raised).toHaveAccessibleName(/1 of 32$/);
    await page.keyboard.press("Enter");
    const selected = raised;
    await expect(selected).toHaveAttribute("aria-pressed", "true");

    await page.mouse.move(first.x, height - 44);
    await page.mouse.down();
    await page.mouse.move(first.x + 100, height - 300, { steps: 8 });
    await expect(field.locator("[data-dragging]")).toHaveCount(1);
    await capture(page, info, "drag");
    await page.keyboard.press("Escape");
    await page.mouse.up();
    await expect(field.locator("[data-dragging]")).toHaveCount(0);
    await expect(field.getByRole("button", { name: /Salt Flats.*1 of 32$/ })).toHaveAttribute("aria-pressed", "true");
    await capture(page, info, "drag-canceled");

    await page.getByLabel("Physical hand size").selectOption("0");
    await expect(slots).toHaveCount(2);
    await expect(field.getByText("0 in hand + 2 offers", { exact: true })).toBeVisible();
    await page.getByLabel("Physical hand size").selectOption("1");
    await page.getByRole("button", { name: "Offers", exact: true }).click();
    await expect(slots).toHaveCount(1);
    await expect(slots.first()).toHaveAccessibleName(/Salt Flats.*1 of 1$/);
    await page.emulateMedia({ reducedMotion: "reduce" });
    await slots.first().focus();
    await expect(raised).toHaveAccessibleName(/1 of 1$/);
    expect(await slots.first().evaluate(button =>
      getComputedStyle(button.firstElementChild!.firstElementChild!).transitionDuration)).toBe("0s");
    await capture(page, info, "single-reduced-motion");

    await pass.click();
    await expect(page.getByText("Passed priority in the sample", { exact: false })).toBeVisible();
    await expect(pass).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Priority stops", exact: true })).toBeVisible();
    expect(commands).toEqual([]);
    expect(sockets).toEqual([]);
  });
}

for (const { width, height } of [{ width: 2540, height: 1429 }, { width: 3160, height: 1975 }]) {
  test(`@browser-lifecycle @T01 keeps the preview HUD and wells legible at ${width}×${height}`, async ({ page }, info) => {
    await page.setViewportSize({ width, height });
    await page.goto(showcase);
    await expect(page.getByText("Sample table · no server", { exact: true })).toBeVisible();
    const phases = page.getByLabel("Turn 8 phases", { exact: true });
    await expect(phases.locator("[aria-current='step']")).toHaveText("Main 1");
    for (const name of ["Upkeep", "Draw", "Main 1", "Combat", "Main 2", "End"]) {
      await expect(phases.getByText(name, { exact: true })).toBeInViewport();
    }
    const pass = page.getByRole("button", { name: "Pass priority", exact: true });
    const stops = page.getByRole("button", { name: "Priority stops", exact: true });
    await expect(page.getByRole("region", { name: "Activity" })).toBeInViewport();
    await expect(pass).toBeInViewport();
    await expect(stops).toBeInViewport();
    const actionBounds = await pass.boundingBox();
    const stopsBounds = await stops.boundingBox();
    expect(stopsBounds!.x + stopsBounds!.width).toBeLessThan(actionBounds!.x);
    expect(stopsBounds!.y + stopsBounds!.height).toBeGreaterThan(height - 18);
    expect(actionBounds!.y + actionBounds!.height).toBeGreaterThan(height - 12);
    for (const figure of await page.locator("[data-seat-figure]").all()) {
      const separation = await figure.evaluate(element => {
        const [, life, hand] = element.children;
        const firstWell = element.closest("[data-seat]")!.querySelector("[data-zone-well]")!;
        const range = document.createRange();
        range.selectNodeContents(life);
        const text = range.getBoundingClientRect();
        return { textTop: text.top, figureBottom: element.children[0].getBoundingClientRect().bottom,
          wellGap: firstWell.getBoundingClientRect().top - hand.getBoundingClientRect().bottom };
      });
      expect(separation.textTop).toBeGreaterThanOrEqual(separation.figureBottom);
      expect(separation.wellGap).toBeGreaterThan(0);
    }
    await capture(page, info, "wide-preview");
    await stops.click();
    const holds = page.getByRole("group", { name: "General holds" });
    await expect(holds.getByRole("checkbox", { name: "Counterable spell or ability" })).toBeVisible();
    await holds.getByRole("checkbox", { name: "Counterable spell or ability" }).check();
    await expect(page.getByRole("button", { name: "Priority stops", exact: true })).toBeVisible();
    await capture(page, info, "wide-stops");
  });
}

test("@browser-lifecycle @T01 scopes preview stops by seat and shows the next phase, end turn and match dialogs", async ({ page }, info) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.goto(showcase);
  const phases = page.getByLabel("Turn 8 phases", { exact: true });
  const combat = phases.getByRole("button", { name: "Combat", exact: true });
  await expect(phases.getByRole("button", { name: "Upkeep" })).toBeVisible();
  await expect(phases.getByRole("button", { name: "Draw" })).toBeVisible();
  await expect(phases.getByRole("button", { name: "Untap" })).toHaveCount(0);
  await combat.click();
  const scopes = page.getByRole("group", { name: "Combat priority stops", exact: true });
  await scopes.getByRole("group", { name: "After attackers" }).getByRole("button", { name: "B", exact: true }).click();
  await scopes.getByRole("group", { name: "After blockers" }).getByRole("button", { name: "D", exact: true }).click();
  const damage = scopes.getByRole("group", { name: "After damage" }).getByRole("button", { name: "Every", exact: true });
  await damage.click();
  await expect(damage).toHaveAttribute("aria-pressed", "true");
  await capture(page, info, "combat-seat-stops");
  await page.keyboard.press("Escape");
  await expect(scopes).toBeHidden();

  const action = page.getByRole("group", { name: "Priority action" });
  await expect(action.getByRole("button", { name: "Pass priority" })).toBeVisible();
  const endTurn = action.getByRole("button", { name: "End turn", exact: true });
  await expect(endTurn).toBeVisible();
  await action.getByRole("button", { name: "Combat", exact: true }).click();
  await expect(phases.locator("[aria-current='step']")).toHaveText("Combat");
  const secondMain = action.getByRole("button", { name: "Second main", exact: true });
  await secondMain.click();
  await expect(phases.locator("[aria-current='step']")).toHaveText("Combat");
  const stops = page.getByRole("button", { name: "Priority stops", exact: true });
  await stops.click();
  const panel = page.getByRole("region", { name: "Priority stops" });
  await expect(panel.getByText("Holding · After damage · Seat A")).toBeVisible();
  await expect(panel.getByText(/After attackers B/)).toBeVisible();
  await expect(panel.getByText(/After blockers D/)).toBeVisible();
  await expect(panel.getByText(/After damage Every/)).toBeVisible();
  for (const hold of ["Target my creatures", "Attack me", "New spell", "New ability", "Counterable spell or ability"]) {
    await expect(panel.getByRole("checkbox", { name: hold })).toBeVisible();
  }
  await stops.click();
  await secondMain.click();
  await expect(phases.locator("[aria-current='step']")).toHaveText("Main 2");
  await expect(endTurn).toBeVisible();
  await endTurn.click();
  await expect(page.getByLabel("Turn 9 phases")).toContainText("Turn 9 · B");
  await expect(action.getByRole("button", { name: "First main", exact: true })).toHaveCount(0);
  await expect(endTurn).toHaveCount(0);
  await expect(action.getByRole("button", { name: "Pass priority", exact: true })).toBeVisible();

  const rewind = page.getByRole("button", { name: "Rewind", exact: true });
  await rewind.click();
  const rewindDialog = page.getByRole("dialog", { name: "Rewind", exact: true });
  await expect(rewindDialog.getByRole("button", { name: "Cancel", exact: true })).toBeFocused();
  await rewindDialog.getByRole("button", { name: "Rewind", exact: true }).click();
  await expect(page.getByLabel("Turn 8 phases")).toBeVisible();
  await expect(rewind).toBeFocused();

  const matchMenu = page.getByRole("button", { name: "Game menu", exact: true });
  await matchMenu.click();
  const gameDialog = page.getByRole("dialog", { name: "Game menu", exact: true });
  await expect(gameDialog.getByRole("button", { name: "Leave game" })).toBeVisible();
  await gameDialog.getByRole("button", { name: "Concede", exact: true }).click();
  const confirmation = page.getByRole("dialog", { name: "Concede", exact: true });
  await expect(confirmation.getByRole("button", { name: "Cancel", exact: true })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(confirmation).toBeHidden();
  await expect(matchMenu).toBeFocused();
  await expect(action.getByRole("button", { name: "Pass priority" })).toBeVisible();
});

async function captureConnected(page: Page, info: TestInfo, label: string) {
  const evidence = process.env.MTG_TABLETOP_EVIDENCE_DIR;
  if (!evidence) return;
  const viewport = page.viewportSize()!;
  await page.screenshot({
    path: `${evidence}/${info.project.name}-${viewport.width}x${viewport.height}-${label}.png`,
    animations: "disabled",
  });
}

const livePod = [
  { commander: "Mishra, Eminent One", cards: "1 Ornithopter\n1 Memnite\n1 Phyrexian Walker\n1 Sol Ring\n95 Mountain" },
  { commander: "Zimone and Dina", cards: "99 Island" },
  { commander: "Adeline, Resplendent Cathar", cards: "99 Plains" },
  { commander: "Krenko, Tin Street Kingpin", cards: "99 Mountain" },
];

const impulseDuel = [
  { commander: "Mishra, Eminent One", cards: "1 Reckless Impulse\n98 Mountain" },
  { commander: "Yargle and Multani", cards: "99 Swamp" },
];

const fanOffer = (page: Page, name: string, seat = "A") =>
  page.getByTestId("tabletop-hand").locator("button[data-playable]")
    .and(page.getByRole("button", { name: new RegExp(`^${name}, ${seat} · Hand`) })).first();
const landOffer = (page: Page) =>
  page.getByTestId("decision-panel").locator('[data-testid^="action-play-land:"]').or(fanOffer(page, "Mountain")).first();

async function requireManualPriority(pages: readonly Page[]) {
  for (const page of pages) {
    const hold = page.getByTestId("hold-priority-toggle");
    if (await hold.count()) {
      if (await hold.getAttribute("aria-pressed") === "false") await hold.click();
    } else {
      const auto = page.getByTestId("auto-pass-toggle");
      if (await auto.getAttribute("aria-pressed") === "true") await auto.click();
    }
  }
}

function observeMoves(page: Page, counts: Map<Page, { streams: number; posts: number }>) {
  const count = { streams: 0, posts: 0 };
  counts.set(page, count);
  page.on("websocket", socket => {
    if (/^\/api\/v1\/games\/[^/]+\/stream$/.test(new URL(socket.url()).pathname)) count.streams++;
  });
  page.on("request", request => {
    if (request.method() === "POST" && /^\/api\/v1\/games\/[^/]+\/commands$/.test(new URL(request.url()).pathname)) count.posts++;
  });
}

test("@browser-rules @T16 @T20 @T29 preserves a staged attack across rendering switches and shows confirmed damage", async ({ browser }, info) => {
  test.setTimeout(process.env.CI ? 330_000 : 180_000);
  const counts = new Map<Page, { streams: number; posts: number }>();
  const sceneRequests = new Map<Page, number>();
  const { contexts, pages } = await startRulesPod(browser, [
    { commander: "Yargle and Multani", cards: "1 Ornithopter\n1 Memnite\n97 Swamp" },
    { commander: "Mishra, Eminent One", cards: "1 Raging Goblin\n98 Mountain" },
    { commander: "Yargle and Multani", cards: "99 Swamp" },
    { commander: "Yargle and Multani", cards: "99 Swamp" },
  ], 2064, { width: 1366, height: 768 }, undefined, async page => {
    observeMoves(page, counts);
    sceneRequests.set(page, 0);
    page.on("request", request => {
      if (/\/assets\/BoardCanvas-/.test(request.url())) sceneRequests.set(page, (sceneRequests.get(page) ?? 0) + 1);
    });
    await page.addInitScript(() => {
      const log: Array<{ key: string; step: string; recipient: string; source?: string; mode?: string; text: string }> = [];
      Object.defineProperty(window, "testDamageCues", { value: log });
      const observer = new MutationObserver(records => {
        for (const record of records) for (const node of record.addedNodes) {
          if (!(node instanceof HTMLElement) || !node.dataset.combatCue) continue;
          log.push({ key: node.dataset.combatCue, step: node.dataset.damageStep!, recipient: node.dataset.damageRecipient!,
            source: node.dataset.damageSource, mode: node.dataset.contactMode, text: node.textContent ?? "" });
        }
      });
      observer.observe(document, { subtree: true, childList: true });
    });
  }, undefined, ["/tabletop", "/tabletop", "/", "/"], undefined, clickMove, "quiet");
  const [defender, attacker, classicC, classicD] = pages;
  const classicSeats = [classicC, classicD];
  const cues = () => defender.evaluate(() => (window as unknown as { testDamageCues: Array<{
    key: string; step: string; recipient: string; source?: string; mode?: string; text: string;
  }> }).testDamageCues);
  const offer = (name: string) => attacker.getByTestId("tabletop-hand").locator("button[data-playable]")
    .and(attacker.getByRole("button", { name: new RegExp(`^${name}, B · Hand`) })).first();
  try {
    for (const page of [defender, attacker]) await expect(page.locator(".game-shell")).toHaveAttribute("data-tabletop", "true");
    for (const page of classicSeats) await expect(page.locator(".game-shell")).not.toHaveAttribute("data-tabletop");
    const mountain = offer("Mountain");
    await driveTo(pages, mountain, info, "Find Seat B's Mountain");
    await clickMove(attacker, mountain);
    const goblin = offer("Raging Goblin");
    await driveTo(pages, goblin, info, "Offer Raging Goblin");
    // This fixture spends its last mana here. Request the two empty main
    // windows explicitly, so both remain observable on a fast server.
    const hold = attacker.getByTestId("hold-priority-toggle");
    if (await hold.getAttribute("aria-pressed") === "false") await hold.click();
    await expect(hold).toHaveAttribute("aria-pressed", "true");
    await clickMove(attacker, goblin);

    const phase = attacker.getByRole("group", { name: "Turn actions" }).getByRole("button", { name: "Combat", exact: true });
    await driveTo(pages, phase, info, "Reach Seat B's combat control");
    await phase.press("Enter");
    const piece = attacker.getByTestId("own-battlefield").getByRole("button", { name: /^Inspect Raging Goblin/ });
    const all = attacker.getByRole("button", { name: "Attack All", exact: true });
    await driveTo(pages, all, info, "Reach Seat B's attacker selection");
    await piece.press("Enter");
    await attacker.getByTestId("player-A").getByRole("button", { name: /^Seat A,/ }).press("Enter");
    const declare = attacker.getByRole("button", { name: "Confirm 1 attacker", exact: true });
    await expect(declare).toBeEnabled();
    expect(await cues()).toEqual([]);
    const shell = attacker.locator(".game-shell");
    const gameId = await shell.getAttribute("data-game-id");
    const draftRevision = await viewRevision(attacker);
    const before = { ...counts.get(attacker)! };
    const field = attacker.getByTestId("meridian-field");
    await expect(field.locator("canvas")).toBeVisible();

    await attacker.getByTestId("open-game-menu").click();
    await attacker.getByRole("button", { name: "Table settings", exact: true }).click();
    const settings = attacker.getByTestId("table-settings");
    await settings.locator("summary").first().click();
    await settings.getByRole("checkbox", { name: "3D battlefield" }).uncheck();
    const animations = settings.getByRole("checkbox", { name: "Board animations" });
    await animations.uncheck();
    await animations.press("Escape");
    await expect(field).toHaveAttribute("data-field-renderer", "dom");
    await expect(field.getByText("2D board", { exact: true })).toBeVisible();
    await expect(field.locator("canvas")).toHaveCount(0);
    await expect(declare).toBeEnabled();
    await expect(shell).toHaveAttribute("data-game-id", gameId!);
    expect(await viewRevision(attacker)).toBe(draftRevision);
    expect(counts.get(attacker)).toEqual(before);
    const submittedAttacks: unknown[] = [];
    attacker.on("request", request => {
      if (request.method() !== "POST" || !new URL(request.url()).pathname.endsWith("/commands")) return;
      const attacks = request.postDataJSON()?.choices?.attackers;
      if (attacks) submittedAttacks.push(attacks);
    });
    const attackerRef = await piece.getAttribute("data-card-ref");
    await clickMove(attacker, declare);
    const secondMain = attacker.getByTestId("phase-rail").locator('[aria-current="step"]')
      .and(attacker.getByRole("button", { name: "Main 2", exact: true }));
    await driveTo(pages, secondMain, info, "Advance an unblocked attack to Seat B's second main");
    // startRulesPod requests reduced motion on every seat. Real contact
    // animation is covered by the dedicated flight-and-clash browser test.
    expect(await defender.evaluate(() => matchMedia("(prefers-reduced-motion: reduce)").matches)).toBe(true);
    const expectedMode = "amount";
    await expect.poll(cues).toEqual([expect.objectContaining({ step: "1", recipient: "A",
      source: await piece.getAttribute("data-card-ref"), mode: expectedMode, text: "−1" })]);
    const state = await projectedState(defender);
    expect(state.players.A.life).toBe(39);
    expect(state.turn.phase).toBe("postcombat_main");
    expect(await cues()).toHaveLength(1);
    expect(submittedAttacks).toEqual([{ [attackerRef!]: "A" }]);
    const activity = defender.getByTestId("activity-panel");
    const damage = "Seat A took 1 combat damage.";
    await expect(activity).toContainText("Raging Goblin attacked Seat A.");
    await expect(activity).not.toContainText("represented trigger(s)");
    const liveRow = activity.getByRole("listitem").filter({ hasText: damage });
    await expect(liveRow.locator(".activity-source")).toHaveText("Raging Goblin");
    await captureConnected(defender, info, "combat-damage-activity");
    await activity.getByRole("button", { name: "Full screen" }).click();
    const history = defender.getByRole("dialog", { name: "Complete game log" });
    const recordedRow = history.getByTestId("public-log-entry").filter({ hasText: damage });
    await expect(recordedRow.locator(".activity-source")).toHaveText("Raging Goblin");
    await expect(history).toContainText("represented trigger(s)");
    await history.getByRole("checkbox", { name: "Show routine entries" }).uncheck();
    await expect(history).not.toContainText("represented trigger(s)");
    await expect(recordedRow).toBeVisible();
    await history.getByRole("button", { name: "Back to table" }).click();
    for (const page of classicSeats) {
      await expect(page.getByTestId("player-A").getByLabel("39 life", { exact: true })).toBeVisible();
      await expect(page.locator(".game-shell")).toHaveAttribute("data-game-id", gameId!);
    }

    const classicLand = landOffer(classicC);
    await driveTo(pages, classicLand, info, "Reach the Classic player's first land");
    const landCount = Number(await classicC.getByTestId("own-battlefield").getAttribute("data-permanent-count"));
    const classicMoves: string[] = [];
    classicC.on("request", request => {
      if (request.method() !== "POST" || !new URL(request.url()).pathname.endsWith("/commands")) return;
      const action = request.postDataJSON()?.action_id;
      if (typeof action === "string" && action.startsWith("play-land:")) classicMoves.push(action);
    });
    await clickMove(classicC, classicLand);
    const classicBoard = classicC.getByTestId("own-battlefield");
    await expect(classicBoard).toHaveAttribute("data-permanent-count", String(landCount + 1));
    const visibleOnMeridian = attacker.getByTestId("player-C").getByRole("button", { name: /^Inspect Swamp/ });
    await expect(visibleOnMeridian).toBeVisible();
    const landRef = await visibleOnMeridian.getAttribute("data-card-ref");
    expect(landRef).toBeTruthy();
    for (const page of pages) {
      const board = (await projectedState(page)).players.C.bf as { id: string; n: string }[];
      expect(board.map(({ id, n }) => ({ id, n }))).toContainEqual({ id: landRef, n: "Swamp" });
    }
    expect(classicMoves).toHaveLength(1);
    for (const page of classicSeats) expect(sceneRequests.get(page)).toBe(0);
    await captureConnected(attacker, info, "mixed-table-meridian");
    await captureConnected(classicC, info, "mixed-table-classic");
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});

test("@browser-rules @T03 @T05 drops a physical land and stages a targeted spell through the live fan", async ({ browser }, info) => {
  test.setTimeout(process.env.CI ? 330_000 : 150_000);
  const counts = new Map<Page, { streams: number; posts: number }>();
  const { contexts, pages } = await startPlaytestPod(browser, [
    { commander: "Mishra, Eminent One", cards: "1 Lightning Bolt\n98 Mountain" },
    { commander: "Yargle and Multani", cards: "99 Swamp" },
  ], 323, { width: 1366, height: 768 }, undefined, page => observeMoves(page, counts), async host => {
    // The peer verifies public state only. Keep the caster on the live renderer.
    const peer = [...counts.keys()].find(page => page !== host)!;
    await peer.evaluate(async () => {
      const { guest } = await (await fetch("/api/v1/me")).json();
      localStorage.setItem("np:tabletop:v1:" + guest.guest_id, JSON.stringify({ scene: false }));
    });
  },
  ["/tabletop", "/tabletop"], undefined, clickMove, "quiet");
  const [caster, peer] = pages;
  const field = caster.getByTestId("own-battlefield");
  // Keep the interactive fan animated. The other seat verifies public state,
  // so it can use the reduced-motion renderer during the pointer sequence.
  await peer.emulateMedia({ reducedMotion: "reduce" });
  const posts = () => counts.get(caster)!.posts;
  const casts: string[] = [];
  caster.on("request", request => {
    if (request.method() !== "POST" || !request.url().endsWith("/commands")) return;
    const action = String(request.postDataJSON().action_id);
    if (action.startsWith("cast:")) casts.push(action);
  });
  async function drag(entry: Locator, destination: Locator, keyboardStart = false) {
    if (keyboardStart) await entry.focus();
    else {
      // During departure the moving print owns the hit, even over another card's resting slot.
      await entry.evaluate(async node => {
        await Promise.allSettled(node.getAnimations({ subtree: true })
          .filter(animation => animation.id === "hand-reflow").map(animation => animation.finished));
      });
      const slot = (await entry.boundingBox())!;
      await caster.mouse.move(slot.x + slot.width / 2, slot.y + slot.height * .74);
    }
    await expect(entry).toHaveAttribute("data-raised", "true");
    const face = entry.locator("[data-fan-face]");
    await face.evaluate(async node => {
      await new Promise(requestAnimationFrame);
      await Promise.allSettled(node.getAnimations().map(animation => animation.finished));
    });
    const from = (await face.boundingBox())!;
    const to = (await destination.boundingBox())!;
    await caster.mouse.move(from.x + from.width * .5, from.y + from.height * .5);
    await caster.mouse.down();
    // Start vertically to play. A horizontal start now reorders the hand.
    await caster.mouse.move(from.x + from.width * .5, from.y + from.height * .5 - 24);
    await caster.mouse.move(to.x + to.width * .55, to.y + to.height * .4, { steps: 3 });
    await expect(entry).toHaveAttribute("data-dragging", "true", { timeout: 2_000 });
    await expect(entry).not.toHaveAttribute("data-reordering", "true");
  }
  try {
    const land = fanOffer(caster, "Mountain");
    await driveTo(pages, land, info, "Wait for the first land play");
    const before = posts();
    // The entire play surface now accepts drops. The adjacent rail must not.
    await drag(land, caster.getByRole("complementary", { name: "Card viewer, stack and activity" }), true);
    await expect(caster.locator("[data-drop-ready]")).toHaveCount(0);
    await caster.mouse.up();
    await expect(land).toBeFocused();
    expect(posts()).toBe(before);
    await drag(land, field);
    await caster.keyboard.press("Escape");
    await caster.mouse.up();
    await expect(land).toBeFocused();
    await expect(caster.locator("[data-dragging], [data-drop-ready]")).toHaveCount(0);
    expect(posts()).toBe(before);
    await drag(land, field);
    expect(posts()).toBe(before);
    await expect(land).toHaveAttribute("data-drop-ready", "true");
    await captureConnected(caster, info, "real-hand-land-drop");
    await caster.mouse.up();
    await expect(field).toHaveAttribute("data-permanent-count", "1", { timeout: 4500 });
    await expect(peer.getByTestId("battlefield-A")).toHaveAttribute("data-permanent-count", "1");
    expect(posts()).toBe(before + 1);
    const bolt = fanOffer(caster, "Lightning Bolt");
    await driveTo(pages, bolt, info, "Reach the issued Lightning Bolt action");
    const beforeCast = posts();
    await drag(bolt, field);
    await expect(caster.locator("[data-drop-ready]")).toBeVisible();
    await expect(bolt.getByText("Release to cast")).toBeVisible();
    const hint = (await bolt.getByText("Release to cast").boundingBox())!;
    const face = (await bolt.locator("[data-fan-face]").boundingBox())!;
    expect(hint.y >= face.y + face.height || hint.y + hint.height <= face.y).toBeTruthy();
    // Chromium rounds the intersection ratio of this transformed label down
    // even when all four edges are well inside the viewport.
    const viewport = caster.viewportSize()!;
    expect(hint.x).toBeGreaterThanOrEqual(0);
    expect(hint.y).toBeGreaterThanOrEqual(0);
    expect(hint.x + hint.width).toBeLessThanOrEqual(viewport.width);
    expect(hint.y + hint.height).toBeLessThanOrEqual(viewport.height);
    await captureConnected(caster, info, "real-hand-cast-drop");
    await caster.mouse.up();
    await expect(caster.locator("[data-drop-ready]")).toHaveCount(0);
    const draft = caster.getByTestId("public-action-draft");
    await expect(draft).toBeVisible();
    await expect(peer.getByText("Lightning Bolt", { exact: true })).toHaveCount(0);
    await caster.getByTestId("player-B").getByLabel("40 life", { exact: true }).click();
    await expect(draft.getByText("1 selected", { exact: true })).toBeVisible();
    expect(posts()).toBe(beforeCast);
    await expect(draft.getByRole("button", { name: "Cast spell", exact: true })).toBeInViewport({ ratio: 1 });
    // The spell stays at its drop position while the player picks targets.
    const flight = caster.locator("[data-flight-ref]");
    await expect(flight).toBeVisible();
    const layer = caster.getByTestId("target-arrow-layer");
    await expect.poll(() => layer.evaluate((node: HTMLCanvasElement) => {
      const source = document.querySelector('[data-flight-ref="' + CSS.escape(node.dataset.sourceRef!) + '"]');
      const portrait = document.querySelector('[data-meridian-avatar="B"]');
      const context = node.getContext("2d");
      if (!source || !portrait || !context) return false;
      const touches = (x: number, y: number, width: number, height: number) => {
        const d = window.devicePixelRatio;
        const pixels = context.getImageData(x * d, y * d, width * d, height * d).data;
        return pixels.some((channel, i) => i % 4 === 3 && channel > 100);
      };
      const card = source.getBoundingClientRect(), player = portrait.getBoundingClientRect();
      return touches(card.left - 8, card.top - 10, card.width + 16, 16) &&
        touches(player.left, player.top, player.width, player.height);
    })).toBe(true);
    await expect(caster.locator("[data-meridian-rail] .table-card-viewer")).toBeVisible();
    await expect(caster.locator("[data-meridian-rail] .activity-panel")).toBeVisible();
    await expect(draft.locator(".meridian-draft-source")).toBeInViewport({ ratio: 1 });
    await captureConnected(caster, info, "real-hand-target-selected");
    await clickMove(caster, draft.getByRole("button", { name: "Cast spell", exact: true }));
    await driveTo(pages, peer.getByTestId("player-B").getByLabel("37 life", { exact: true }), info, "Resolve the spell");
    expect(casts).toHaveLength(1);
    for (const page of pages) {
      await expect(page.getByTestId("player-B").getByLabel("37 life", { exact: true })).toBeVisible();
      expect(counts.get(page)!.streams).toBe(1);
    }
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});

test("@browser-rules @T11 @T15 names the resolving damage spell in activity and history", async ({ browser }, info) => {
  test.setTimeout(150_000);
  const { contexts, pages } = await startRulesPod(browser, [
    { commander: "Mishra, Eminent One", cards: "1 Lightning Bolt\n98 Mountain" },
    { commander: "Yargle and Multani", cards: "99 Swamp" },
  ], 323, { width: 1366, height: 768 }, undefined, undefined, undefined, ["/tabletop", "/tabletop"]);
  const [caster, recipient] = pages;
  try {
    const land = fanOffer(caster, "Mountain");
    await driveTo(pages, land, info, "Reach the first Mountain");
    await clickMove(caster, land);
    const bolt = fanOffer(caster, "Lightning Bolt");
    await driveTo(pages, bolt, info, "Find Lightning Bolt");
    await bolt.press("Enter");
    const draft = caster.getByTestId("public-action-draft");
    await caster.getByTestId("player-B").getByRole("button", { name: /^Seat B,/ }).press("Enter");
    await expect(draft.getByText("1 selected", { exact: true })).toBeVisible();
    await clickMove(caster, draft.getByRole("button", { name: "Cast spell", exact: true }));
    await driveTo(pages, recipient.getByTestId("player-B").getByLabel("37 life", { exact: true }), info, "Resolve Bolt");
    const damage = "Lightning Bolt dealt 3 damage to Seat B.";
    for (const page of pages) {
      const row = page.getByTestId("activity-panel").getByRole("listitem").filter({ hasText: damage });
      await expect(row.locator(".activity-source")).toHaveText("Lightning Bolt");
    }
    await captureConnected(recipient, info, "spell-damage-activity");
    await recipient.reload();
    await recipient.getByTestId("activity-panel").getByRole("button", { name: "Full screen" }).click();
    const history = recipient.getByRole("dialog", { name: "Complete game log" });
    const row = history.getByTestId("public-log-entry").filter({ hasText: damage });
    await expect(row.locator(".activity-source")).toHaveText("Lightning Bolt");
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});

test("@browser-rules @T28 agrees on the first manual main with and without server empty skips", async ({ browser }, info) => {
  test.setTimeout(120_000);
  const fast = process.env.MTG_AUTO_PASS_EMPTY_PRIORITY === "1";
  const passes = new Map<Page, number>();
  const { contexts, pages } = await startRulesPod(browser, [
    { commander: "Yargle and Multani", cards: "99 Swamp" },
    { commander: "Mishra, Eminent One", cards: "99 Island" },
  ], 5591, { width: 1366, height: 768 }, undefined, (page) => {
    passes.set(page, 0);
    page.on("request", request => {
      if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/commands")
        && request.postDataJSON()?.action_id === "pass") passes.set(page, passes.get(page)! + 1);
    });
  }, undefined, ["/tabletop", "/tabletop"]);
  try {
    const [active] = pages;
    await expect(active.getByTestId("priority-label")).toHaveText("Manual main priority");
    await expect(active.getByTestId("action-pass")).toBeEnabled();
    await expect(active.getByTestId("tabletop-hand").getByRole("button", { name: /^Swamp, A · Hand/ }).first()).toBeVisible();
    const state = await projectedState(active);
    expect(state.turn).toMatchObject({ seq: 1, active: "A", phase: "precombat_main", step: "main", priority: "A" });
    expect(Boolean(state.turn.fast_empty_priority)).toBe(fast);
    for (const seat of ["A", "B"]) expect(state.players[seat]).toMatchObject({ life: 40, hand_n: 7, lib_n: 92 });
    const before = [...passes.values()].reduce((total, count) => total + count, 0);
    // Duels skip the first draw step entirely. Only upkeep gives priority
    // before the first main phase, once per seat unless the server skips it.
    expect(pages.map(page => passes.get(page))).toEqual(fast ? [0, 0] : [1, 1]);
    await info.attach("manual-main-priority-requests", {
      contentType: "application/json",
      body: JSON.stringify({ fastEmpty: fast, browserPassPosts: before, turn: 1, phase: "precombat_main",
        active: "A", handSizes: { A: state.players.A.hand_n, B: state.players.B.hand_n } }),
    });
    await active.locator("[data-priority-stops]").press("Enter");
    await expect(active.locator(".priority-controls-panel").getByText(
      "Priority held · Manual main priority", { exact: true },
    )).toBeVisible();
    await capture(active, info, fast ? "engine-empty-skips" : "browser-empty-passes");
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});

test("@browser-rules @T26 saves the attack stop and preserves its priority windows on the current actor", async ({ browser }, info) => {
  test.skip(process.env.MTG_AUTO_PASS_EMPTY_PRIORITY !== "1", "This connected test requires fast-empty priority.");
  test.setTimeout(120_000);
  const { contexts, pages } = await startPlaytestPod(browser, [
    { commander: "Yargle and Multani", cards: "99 Swamp" },
    { commander: "Mishra, Eminent One", cards: "99 Island" },
  ], 5592, { width: 1366, height: 768 }, undefined, undefined, undefined, ["/tabletop", "/"]);
  const [pilot, opponent] = pages;
  async function readSettings(page: Page, path: string) {
    return page.evaluate(async endpoint => {
      const tab = sessionStorage.getItem("commander-browser-tab");
      if (!tab) throw new Error("Missing browser tab identity");
      const response = await fetch(endpoint, { headers: { "X-Commander-Tab": tab }, cache: "no-store" });
      if (!response.ok) throw new Error("Priority settings request failed: " + response.status);
      return response.json();
    }, path);
  }
  try {
    await expect(pilot.getByTestId("priority-label")).toHaveText("Manual main priority");
    const game = await pilot.locator(".game-shell").getAttribute("data-game-id");
    const holdsPath = "/api/v1/games/" + game + "/priority-holds";
    const settingsPath = "/api/v1/me/table-preferences";
    await pilot.locator("[data-priority-stops]").press("Enter");
    const stop = pilot.locator(".priority-controls-panel").getByRole("checkbox", { name: "Attack me", exact: true });
    await expect(stop).not.toBeChecked();
    await stop.check();
    await expect.poll(async () => (await readSettings(pilot, settingsPath)).preferences?.holdOpponentAttacks).toBe(true);
    await expect.poll(async () => (await readSettings(pilot, holdsPath)).holds?.preserve_empty).toBe(true);
    expect((await readSettings(opponent, settingsPath)).preferences?.holdOpponentAttacks).toBeUndefined();
    expect((await readSettings(opponent, holdsPath)).holds?.preserve_empty).toBeFalsy();

    await pilot.reload();
    await expect(pilot.getByTestId("priority-label")).toHaveText("Manual main priority");
    await pilot.locator("[data-priority-stops]").press("Enter");
    await expect(stop).toBeChecked();
    await expect(pilot.getByTestId("action-pass")).toBeEnabled();
    await expect(pilot.getByTestId("meridian-field").locator("canvas")).toBeVisible();
    await expect(pilot.getByTestId("tabletop-hand").locator("[data-fan-entry]").first()).toBeVisible();
    await captureConnected(pilot, info, "activity-priority-stops");

    await stop.uncheck();
    await expect.poll(async () => (await readSettings(pilot, settingsPath)).preferences?.holdOpponentAttacks).toBe(false);
    await expect.poll(async () => (await readSettings(pilot, holdsPath)).holds?.preserve_empty).toBe(false);
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});

test("@browser-rules @T27 applies and reopens real match stops independently of account defaults", async ({ browser }, info) => {
  test.skip(process.env.MTG_AUTO_PASS_EMPTY_PRIORITY !== "1", "This connected test requires fast-empty priority on the test server.");
  test.setTimeout(120_000);
  const { contexts, pages } = await startPlaytestPod(browser, [
    { commander: "Yargle and Multani", cards: "99 Swamp" },
    { commander: "Mishra, Eminent One", cards: "99 Island" },
  ], 4671, { width: 1366, height: 768 }, undefined, undefined, undefined, ["/tabletop", "/"]);
  const [meridian, classic] = pages;
  try {
    const readPrivate = (page: Page, path: string) => page.evaluate(async route => {
      const tab = sessionStorage.getItem("commander-browser-tab");
      if (!tab) throw new Error("Missing browser tab identity");
      const response = await fetch(route, { headers: { "X-Commander-Tab": tab }, cache: "no-store" });
      if (!response.ok) throw new Error("Priority settings request failed: " + response.status);
      return response.json();
    }, path);
    const game = await meridian.locator(".game-shell").getAttribute("data-game-id");
    expect(game).toBeTruthy();
    const path = "/api/v1/games/" + game + "/priority-holds";
    const panel = meridian.locator(".priority-controls-panel");
    const expand = () => meridian.locator("[data-priority-stops]").press("Enter");
    const summary = panel.getByRole("list", { name: "Configured phase stops" });
    await expand();
    const revision = meridian.getByTestId("priority-stop-revision");
    await expect(revision).toBeVisible();
    const receipt = await readPrivate(meridian, path);
    await expect(revision).toHaveAttribute("title", receipt.policy.revision);
    await meridian.getByTestId("phase-rail").getByRole("button", { name: "End", exact: true }).click();
    const stop = meridian.getByTestId("meridian-phase-stops").getByRole("group", { name: "End step", exact: true })
      .getByRole("button", { name: "Every", exact: true });
    await stop.click();
    await expect(stop).toHaveAttribute("aria-pressed", "true");
    await stop.press("Escape");
    await expect(summary.getByRole("listitem").filter({ hasText: "End step" })).toContainText("Every seat");
    await expect.poll(async () => (await readPrivate(meridian, path)).holds?.steps).toContain("end_step");
    await expect(revision).not.toHaveAttribute("title", receipt.policy.revision);
    expect((await readPrivate(meridian, "/api/v1/me/table-preferences")).preferences?.priorityStops ?? []).not.toContain("end_step");
    const opponentPolicy = await readPrivate(classic, path);
    expect(opponentPolicy.policy.seat).toBe("B");
    expect(opponentPolicy.holds).toBeNull();

    await meridian.reload();
    await expect(meridian.getByTestId("meridian-field").locator("canvas")).toBeVisible();
    await expand();
    await expect(revision).toBeVisible();
    await expect(summary.getByRole("listitem").filter({ hasText: "End step" })).toContainText("Every seat");
    await panel.getByText("More stop options", { exact: true }).click();
    const clipped = await panel.locator(".combat-stop-options button").evaluateAll(buttons =>
      buttons.filter(button => button.scrollWidth > button.clientWidth + 1).map(button => button.textContent));
    expect(clipped).toEqual([]);
    await capture(meridian, info, "match-priority-policy");
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});

async function reachOnKeyboard(pages: readonly Page[], offer: Locator, passEarlierCombat = false) {
  for (let visit = 0; visit < 75; visit++) {
    if (await offer.isVisible() && await offer.isEnabled({ timeout: 250 }).catch(() => false)) return;
    let advanced = false;
    for (const page of pages) {
      const control = page.getByTestId("action-pass");
      if (await control.isVisible() && await control.isEnabled({ timeout: 250 }).catch(() => false)) {
        await pressMove(page, control);
        advanced = true;
        break;
      }
    }
    if (!advanced && passEarlierCombat) for (const page of pages) {
      const none = page.getByRole("button", { name: "No Attacks", exact: true });
      if (await none.isVisible()) {
        await pressMove(page, none);
        advanced = true;
        break;
      }
    }
    if (!advanced) await offer.waitFor({ state: "visible", timeout: 300 }).catch(() => undefined);
  }
  await expect(offer).toBeVisible();
}

for (const globalShortcuts of [true, false]) test(
  "@browser-rules @T24 keeps, casts and accesses history on the keyboard with global shortcuts "
    + (globalShortcuts ? "enabled" : "disabled"), async ({ browser }, info) => {
  test.setTimeout(120_000);
  const counts = new Map<Page, { streams: number; posts: number }>();
  const { contexts, pages } = await startRulesPod(browser, [
    { commander: "Yargle and Multani", cards: "1 Sol Ring\n98 Swamp" },
    { commander: "Mishra, Eminent One", cards: "1 An Offer You Can't Refuse\n98 Island" },
  ], 323, { width: 1366, height: 768 }, undefined, page => observeMoves(page, counts),
  undefined, ["/", "/tabletop"], undefined, pressMove);
  const [classic, meridian] = pages;
  const roomForm = meridian.getByTestId("decision-panel");
  const activeDraft = roomForm.getByTestId("public-action-draft");
  const pass = (page: Page) => page.getByTestId("action-pass");
  const meridianOffer = (name: string) => meridian.getByTestId("tabletop-hand").locator("button[data-playable]")
    .and(meridian.getByRole("button", { name: new RegExp("^" + name + ", B · Hand") })).first();


  try {
    if (!globalShortcuts) {
      const menu = meridian.getByTestId("open-game-menu");
      await menu.press("Enter");
      await meridian.getByRole("button", { name: "Table settings", exact: true }).press("Enter");
      const settings = meridian.getByTestId("table-settings");
      await expect(settings).toBeVisible();
      if (await settings.getAttribute("open") === null) await settings.locator(":scope > summary").press("Space");
      await expect(settings).toHaveAttribute("open", "");
      const toggle = settings.getByRole("checkbox", { name: "Global table shortcuts", exact: true });
      await expect(toggle).toBeChecked();
      await toggle.press("Space");
      await expect(toggle).not.toBeChecked();
      await toggle.press("Escape");
      await expect(meridian.locator(".game-menu")).not.toHaveAttribute("open", "");
      await meridian.keyboard.press("Control+k");
      await expect(meridian.getByTestId("table-command-palette")).toBeHidden();
    }
    for (const page of pages) {
      const hold = page.getByTestId("hold-priority-toggle");
      const auto = page.getByTestId("auto-pass-toggle");
      if (await hold.count() && await hold.getAttribute("aria-pressed") === "false") await hold.press("Enter");
      if (await auto.count() && await auto.getAttribute("aria-pressed") === "true") await auto.press("Enter");
    }
    const swamp = classic.getByTestId("decision-panel").locator('[data-testid^="action-play-land:"]').first();
    await reachOnKeyboard(pages, swamp);
    await pressMove(classic, swamp);
    const island = meridianOffer("Island");
    await reachOnKeyboard(pages, island);
    await meridian.getByRole("link", { name: "Skip to hand", exact: true }).press("Enter");
    await meridian.keyboard.press("Tab");
    const islandRef = await island.getAttribute("data-fan-entry");
    for (let card = 0; card < 7; card++) {
      if (await meridian.evaluate(() => (document.activeElement as HTMLElement | null)?.dataset.fanEntry) === islandRef) break;
      await meridian.keyboard.press("ArrowRight");
    }
    await expect(island).toBeFocused();
    await pressMove(meridian, island);

    const ring = classic.getByTestId("decision-panel").locator('[data-testid^="action-cast:"]').filter({ hasText: "Sol Ring" }).first();
    await reachOnKeyboard(pages, ring);
    await pressMove(classic, ring);
    const counter = meridianOffer("An Offer You Can't Refuse");
    await reachOnKeyboard(pages, counter);
    await meridian.getByTestId("auto-mana-top-toggle").press("Enter");
    await expect(meridian.getByTestId("auto-mana-top-toggle")).toHaveText("Manual mana");
    const beforeDraft = counts.get(meridian)!.posts;
    await counter.press("Enter");
    await expect(activeDraft).toBeVisible();
    await activeDraft.getByRole("button", { name: "Cancel", exact: true }).press("Escape");
    await expect(counter).toBeFocused();
    await counter.press("Enter");
    await expect(activeDraft).toBeVisible();
    await meridian.getByRole("button", { name: "Collapse hand", exact: true }).press("Enter");
    await expect(meridian.getByTestId("tabletop-hand")).toHaveCount(0);
    await activeDraft.getByRole("button", { name: "Cancel", exact: true }).press("Escape");
    await expect(roomForm).toBeFocused();
    expect(counts.get(meridian)!.posts).toBe(beforeDraft);
    await meridian.getByRole("button", { name: "Show hand", exact: true }).press("Enter");
    await counter.press("Enter");
    const ringTarget = meridian.getByTestId("stack-panel").getByRole("button", { name: "Select Sol Ring" });
    await ringTarget.press("Enter");
    await expect(activeDraft.getByText("1 selected", { exact: true })).toBeVisible();
    await expect(ringTarget).toHaveAttribute("aria-pressed", "true");
    await activeDraft.getByRole("button", { name: "Use manual mana" }).press("Enter");
    const parked = meridian.locator(".manual-cast-draft");
    await expect(parked).toContainText("An Offer You Can't Refuse");
    expect(counts.get(meridian)!.posts).toBe(beforeDraft);
    const source = meridian.getByTestId("own-battlefield").getByRole("button", { name: "Inspect Island", exact: true });
    await pressMove(meridian, source);
    await expect(meridian.getByTestId("own-battlefield").getByRole("button", { name: "Inspect Island, tapped", exact: true })).toBeVisible();
    await parked.getByRole("button", { name: "Resume cast" }).press("Enter");
    await expect(activeDraft.getByText("1 selected", { exact: true })).toBeVisible();
    await expect(ringTarget).toHaveAttribute("aria-pressed", "true");
    await pressMove(meridian, activeDraft.getByTestId("submit-choice"));
    expect(counts.get(meridian)!.posts).toBe(beforeDraft + 2);

    await meridian.getByRole("link", { name: "Skip to game menu", exact: true }).press("Enter");
    await expect(meridian.getByTestId("open-game-menu")).toBeFocused();
    if (await meridian.locator(".game-menu").getAttribute("open") === null) await meridian.keyboard.press("Enter");
    const history = meridian.getByTestId("open-recent-activity");
    await expect(history).toBeVisible();
    await history.press("Enter");
    const log = meridian.getByTestId("public-game-log");
    await expect(log).toBeVisible();
    await expect(log.getByText("Played Island.", { exact: true })).toBeVisible();
    await log.getByRole("button", { name: "Back to table", exact: true }).press("Enter");
    await expect(log).toHaveCount(0);
    const hold = meridian.getByTestId("hold-priority-toggle");
    if (await hold.getAttribute("aria-pressed") === "true") await hold.press("Enter");
    await expect(hold).toHaveAttribute("aria-pressed", "false");
    await captureConnected(meridian, info, "meridian-keyboard-command-and-history" + (globalShortcuts ? "" : "-shortcuts-off"));
  } finally {
    for (const context of contexts) await context.close();
  }
});

async function finishCombatOnKeyboard(pages: readonly Page[], counts: Map<Page, { streams: number; posts: number }>) {
  const [defender, attacker] = pages;
  const all = attacker.getByRole("button", { name: "Attack All", exact: true });
  await reachOnKeyboard(pages, all);
  const goblin = attacker.getByTestId("own-battlefield").getByRole("button", { name: /^Inspect Raging Goblin/ });
  const beforeAttack = counts.get(attacker)!.posts;
  await goblin.press("Space");
  const declaration = attacker.getByRole("button", { name: "Confirm 1 attacker", exact: true });
  if (pages.length > 2) {
    await expect(declaration).toBeDisabled();
    await attacker.getByTestId("player-A").getByRole("button", { name: /^Seat A,/ }).press("Enter");
  }
  await expect(declaration).toBeEnabled();
  expect(counts.get(attacker)!.posts).toBe(beforeAttack);
  await pressMove(attacker, declaration);

  const confirm = defender.getByRole("button", { name: "Confirm blockers", exact: true });
  await reachOnKeyboard(pages, confirm);
  const incoming = defender.getByTestId("battlefield-B").getByRole("button", { name: /^Inspect Raging Goblin/ });
  const first = defender.getByTestId("own-battlefield").getByRole("button", { name: /^Inspect Ornithopter/ });
  const second = defender.getByTestId("own-battlefield").getByRole("button", { name: /^Inspect Memnite/ });
  const beforeBlocks = counts.get(defender)!.posts;
  await first.focus();
  await defender.keyboard.press(pages.length === 2 ? "End" : "ArrowRight");
  await expect(second).toBeFocused();
  await defender.keyboard.press("Space");
  await incoming.press("Enter");
  await second.focus();
  await defender.keyboard.press(pages.length === 2 ? "Home" : "ArrowLeft");
  await expect(first).toBeFocused();
  await defender.keyboard.press("Space");
  await incoming.press("Enter");
  await expect(confirm).toHaveAccessibleDescription(/Ornithopter blocks Raging Goblin/);
  await expect(confirm).toHaveAccessibleDescription(/Memnite blocks Raging Goblin/);
  expect(counts.get(defender)!.posts).toBe(beforeBlocks);
  await pressMove(defender, confirm);
  expect(counts.get(defender)!.posts).toBe(beforeBlocks + 1);

  const damage = attacker.locator('[data-testid="decision-panel"][data-decision-kind="combat.damage"]');
  const submit = damage.getByTestId("submit-choice");
  const damageTo = (name: string) => damage.getByRole("spinbutton", { name: "Raging Goblin damage to " + name, exact: true });
  await reachOnKeyboard(pages, damageTo("Ornithopter"));
  for (const [name, value] of [["Ornithopter", "1"], ["Memnite", "0"]] as const) {
    const amount = damageTo(name);
    await amount.press("Control+a");
    await amount.press(value);
  }
  await expect(damage).toContainText("1 assigned · 0 remaining");
  await pressMove(attacker, submit);
  await expect.poll(async () => {
    const { players } = await projectedState(defender);
    return players.A.bf.find((row: { n: string }) => row.n === "Ornithopter")?.dmg;
  }).toBe(1);

  const menu = defender.getByTestId("open-game-menu");
  await menu.press("Enter");
  await defender.getByTestId("open-recent-activity").press("Enter");
  const log = defender.getByTestId("public-game-log");
  await expect(log).toContainText("Raging Goblin");
  await log.getByRole("button", { name: "Back to table", exact: true }).press("Enter");
  await expect(log).toHaveCount(0);

  const nextSeat = pages.length === 2 ? "A" : "C";
  await reachOnKeyboard(pages, defender.locator('.game-shell[data-active-player="' + nextSeat + '"] #meridian-battlefield'));
  await expect.poll(async () => {
    const { players, turn } = await projectedState(defender);
    return [turn.active, players.A.bf.find((row: { n: string }) => row.n === "Ornithopter")?.dmg ?? 0];
  }).toEqual([nextSeat, 0]);
  const hold = attacker.getByTestId("hold-priority-toggle");
  await expect(hold).toHaveAttribute("aria-pressed", "true");
  await hold.press("Enter");
  await expect(hold).toHaveAttribute("aria-pressed", "false");
  for (const page of pages) {
    expect(counts.get(page)!.streams).toBe(1);
    await expect(page.locator("body")).not.toHaveAttribute("data-keyboard-witness-pointer", "used");
  }
}

test("@browser-rules @T24 navigates both sides of live combat and allocates damage with keys", async ({ browser }, info) => {
  test.setTimeout(240_000);
  const counts = new Map<Page, { streams: number; posts: number }>();
  const { contexts, pages } = await startRulesPod(browser, [
    { commander: "Yargle and Multani", cards: "1 Ornithopter\n1 Memnite\n97 Swamp" },
    { commander: "Mishra, Eminent One", cards: "1 Raging Goblin\n98 Mountain" },
    { commander: "Yargle and Multani", cards: "99 Swamp" },
    { commander: "Yargle and Multani", cards: "99 Swamp" },
  ], 2064, { width: 1366, height: 768 }, undefined, page => observeMoves(page, counts), undefined,
  ["/tabletop", "/tabletop", "/", "/"], undefined, pressMove);
  const [defender, attacker] = pages;
  const act = async (page: Page, control: Locator) => {
    await reachOnKeyboard(pages, control);
    await pressMove(page, control);
  };
  try {
    for (const page of pages) {
      await page.evaluate(() => document.addEventListener("pointerdown", () => {
        document.body.dataset.keyboardWitnessPointer = "used";
      }));
      const hold = page.getByTestId("hold-priority-toggle");
      const auto = page.getByTestId("auto-pass-toggle");
      if (await hold.count() && await hold.getAttribute("aria-pressed") === "false") await hold.press("Enter");
      if (await auto.count() && await auto.getAttribute("aria-pressed") === "true") await auto.press("Enter");
    }
    await act(defender, fanOffer(defender, "Ornithopter"));
    await act(defender, fanOffer(defender, "Memnite"));
    await act(attacker, fanOffer(attacker, "Mountain", "B"));
    await act(attacker, fanOffer(attacker, "Raging Goblin", "B"));

    await finishCombatOnKeyboard(pages, counts);
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});

for (const globalShortcuts of [true, false]) test(
  "@browser-rules @T24 completes one connected duel by keyboard with shortcuts "
    + (globalShortcuts ? "enabled" : "disabled"), async ({ browser }) => {
  test.setTimeout(420_000);
  const counts = new Map<Page, { streams: number; posts: number }>();
  // This deck order and seed make the white setup, blue response and later red
  // attack available through the real opening draws.
  const { contexts, pages } = await startRulesPod(browser, [
    {"commander": "Chulane, Teller of Tales", "cards": "40 Plains\n1 Memnite\n6 Plains\n1 An Offer You Can't Refuse\n10 Plains\n1 Lunarch Veteran // Luminous Phantom\n9 Plains\n1 Island\n15 Plains\n1 Ornithopter\n7 Plains\n1 Soul Warden\n6 Plains"},
    {"commander": "Mishra, Eminent One", "cards": "11 Mountain\n1 Raging Goblin\n20 Mountain\n1 Lotus Petal\n66 Mountain"},
  ], 70156, { width: 1366, height: 768 }, undefined, page => observeMoves(page, counts),
  undefined, ["/tabletop", "/tabletop"], undefined, pressMove);
  const [defender, attacker] = pages;
  const play = async (page: Page, seat: string, name: string) => {
    const offer = fanOffer(page, name, seat);
    await reachOnKeyboard(pages, offer, true);
    await pressMove(page, offer);
  };
  try {
    for (const page of pages) {
      await page.evaluate(() => document.addEventListener("pointerdown", () => {
        document.body.dataset.keyboardWitnessPointer = "used";
      }));
      if (!globalShortcuts) {
        const menu = page.getByTestId("open-game-menu");
        await menu.press("Enter");
        await page.getByRole("button", { name: "Table settings", exact: true }).press("Enter");
        const settings = page.getByTestId("table-settings");
        if (await settings.getAttribute("open") === null) await settings.locator(":scope > summary").press("Space");
        const shortcuts = settings.getByRole("checkbox", { name: "Global table shortcuts", exact: true });
        await shortcuts.press("Space");
        await expect(shortcuts).not.toBeChecked();
        await shortcuts.press("Escape");
      }
      const hold = page.getByTestId("hold-priority-toggle");
      if (await hold.getAttribute("aria-pressed") === "false") await hold.press("Enter");
      await expect(hold).toHaveAttribute("aria-pressed", "true");
    }

    await play(defender, "A", "Plains");
    await play(defender, "A", "Ornithopter");
    await play(defender, "A", "Soul Warden");
    await play(attacker, "B", "Mountain");
    await play(defender, "A", "Plains");
    await play(defender, "A", "Lunarch Veteran[^,]*");
    await play(defender, "A", "Memnite");

    const order = defender.locator('[data-testid="decision-panel"][data-decision-kind="trigger.order"]');
    const earlier = order.getByRole("button", { name: "Move trigger 2 earlier in resolution" });
    await reachOnKeyboard(pages, earlier);
    const triggers = order.locator(".trigger-order-info > strong");
    const initialOrder = await triggers.allTextContents();
    expect(initialOrder).toHaveLength(2);
    expect(new Set(initialOrder).size).toBe(2);
    const beforeOrder = counts.get(defender)!.posts;
    await earlier.press("Enter");
    await expect(triggers).toHaveText([...initialOrder].reverse());
    expect(counts.get(defender)!.posts).toBe(beforeOrder);
    const beforeCommit = await viewRevision(defender);
    await order.getByTestId("submit-choice").focus();
    await defender.keyboard.down("Enter");
    try {
      await expect.poll(() => viewRevision(defender)).toBeGreaterThan(beforeCommit);
      const nextPass = defender.getByTestId("action-pass");
      await expect(nextPass).toBeEnabled();
      await nextPass.focus();
      await defender.keyboard.down("Enter");
      expect(counts.get(defender)!.posts).toBe(beforeOrder + 1);
    } finally {
      await defender.keyboard.up("Enter");
    }

    await play(attacker, "B", "Mountain");
    await play(defender, "A", "Island");
    await play(attacker, "B", "Lotus Petal");
    const counter = fanOffer(defender, "An Offer You Can't Refuse");
    await reachOnKeyboard(pages, counter);
    await defender.getByTestId("auto-mana-top-toggle").press("Enter");
    await expect(defender.getByTestId("auto-mana-top-toggle")).toHaveText("Manual mana");
    const beforeCast = counts.get(defender)!.posts;
    await counter.press("Enter");
    const draft = defender.getByTestId("public-action-draft");
    await expect(draft).toBeVisible();
    await defender.getByRole("button", { name: "Collapse hand", exact: true }).press("Enter");
    await expect(defender.getByTestId("tabletop-hand")).toHaveCount(0);
    await draft.getByRole("button", { name: "Cancel", exact: true }).press("Escape");
    await expect(defender.getByTestId("decision-panel")).toBeFocused();
    expect(counts.get(defender)!.posts).toBe(beforeCast);
    await defender.getByRole("button", { name: "Show hand", exact: true }).press("Enter");
    await counter.press("Enter");
    const petal = defender.getByTestId("stack-panel").getByRole("button", { name: "Select Lotus Petal" });
    await petal.press("Enter");
    await expect(draft.getByText("1 selected", { exact: true })).toBeVisible();
    await draft.getByRole("button", { name: "Use manual mana" }).press("Enter");
    const parked = defender.locator(".manual-cast-draft");
    await expect(parked).toContainText("An Offer You Can't Refuse");
    expect(counts.get(defender)!.posts).toBe(beforeCast);
    await pressMove(defender, defender.getByTestId("own-battlefield").getByRole("button", { name: "Inspect Island", exact: true }));
    await parked.getByRole("button", { name: "Resume cast" }).press("Enter");
    await expect(petal).toHaveAttribute("aria-pressed", "true");
    await pressMove(defender, draft.getByTestId("submit-choice"));
    expect(counts.get(defender)!.posts).toBe(beforeCast + 2);

    await play(attacker, "B", "Raging Goblin");
    await finishCombatOnKeyboard(pages, counts);
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});

test("@browser-lifecycle keeps Meridian spectator controls clear of public seat headings", async ({ browser }, info) => {
  if (process.env.CI) test.setTimeout(180_000);
  const desktop = { width: 1440, height: 900 };
  const portrait = { width: 390, height: 844 };
  const deck = { commander: "Yargle and Multani", cards: "99 Swamp" };
  const { contexts, pages: [host] } = await startPlaytestPod(browser, [deck, deck], 323, desktop,
    undefined, page => page.emulateMedia({ reducedMotion: "reduce" }), undefined, ["/tabletop", "/tabletop"]);
  try {
    const game = await host.locator(".game-shell").getAttribute("data-game-id");
    await host.setViewportSize(portrait);
    const playerField = host.getByTestId("meridian-field");
    await expect(playerField.getByTestId("player-A").getByText("Seat A", { exact: true })).toBeInViewport();
    await expect(playerField.getByRole("button", { name: "Collapse hand", exact: true })).toBeInViewport();
    await expect(host.getByTestId("tabletop-hand")).toBeVisible();
    await expect(host.getByRole("combobox", { name: "Board view" })).toHaveCount(0);
    await capture(host, info, "spectator-neighbor-player");

    for (const viewport of [desktop, portrait]) {
      const mobile = viewport === portrait;
      const context = await browser.newContext({ viewport, isMobile: mobile, hasTouch: mobile, reducedMotion: "reduce" });
      contexts.push(context);
      const watcher = await context.newPage();
      const commands: string[] = [];
      watcher.on("request", request => {
        if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/commands")) commands.push(request.method());
      });
      await watcher.goto("/tabletop#/public");
      await watcher.getByTestId("display-name").fill("Table observer");
      await watcher.getByTestId("create-guest").click();
      await watcher.locator(`li[data-game-id="${game}"]`).getByRole("button", { name: "Watch game", exact: true }).click();
      // The shell connects before the lazy table has loaded. Each watcher
      // starts cold while the player canvases are still mounted.
      await expect(watcher.getByTestId("meridian-field")).toBeVisible({ timeout: 55_000 });
      await expect(watcher.getByTestId("watch-mode")).toBeVisible();
      const view = watcher.getByRole("combobox", { name: "Board view", exact: true });
      const stack = watcher.getByRole("button", { name: /^Show stack$|^Hide stack$/ });
      await expect(view).toHaveValue("");
      const seat = watcher.getByTestId("meridian-field").getByTestId("player-A");
      await expect(seat.getByText("Seat A", { exact: true })).toBeInViewport();
      await expect(seat.getByLabel("40 life", { exact: true })).toBeInViewport();
      await expect(view).toBeInViewport();
      await expect(stack).toBeInViewport();
      await capture(watcher, info, "spectator-full-table");

      const controls = watcher.locator(".meridian-board-controls");
      const bounds = (await controls.boundingBox())!;
      const seatLabels = seat.locator("[data-seat-target] > :is(strong, small, span:not([data-meridian-avatar])), [data-meridian-plinth] > strong");
      const overlaps = await seatLabels.evaluateAll((nodes, { x, y, width, height }) => nodes.flatMap(node => {
        const rect = node.getBoundingClientRect();
        return rect.left < x + width && rect.right > x && rect.top < y + height && rect.bottom > y ? [node.textContent] : [];
      }), bounds);
      expect(overlaps, `Board view or stack toggle overlaps Seat A at ${viewport.width}px`).toEqual([]);

      await view.selectOption("B");
      await expect(watcher.getByTestId("meridian-field").getByTestId("player-B")).toBeVisible();
      await expect(seat).toHaveCount(0);
      await view.selectOption("");
      await expect(seat).toBeVisible();
      await view.focus();
      await watcher.keyboard.press("Tab");
      await expect(stack).toBeFocused();
      const stackLabel = await stack.textContent();
      await watcher.keyboard.press("Enter");
      await expect(stack).not.toHaveText(stackLabel!);
      await watcher.keyboard.press("Shift+Tab");
      await expect(view).toBeFocused();
      await expect(watcher.getByTestId("tabletop-hand")).toHaveCount(0);
      await expect(watcher.locator('[data-testid^="action-"]')).toHaveCount(0);
      const packet = await projectedPacket(watcher);
      expect(packet.principal).toBe("spectator");
      expect(packet.decision).toBeNull();
      expect(commands).toEqual([]);
      // Retire this WebGL context before opening the next observer.
      await context.close();
      contexts.pop();
    }
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});

test("@browser-lifecycle @T02 keeps the active command owner and session while changing renderer", async ({ browser }, info) => {
  // Four isolated players and the detached board share one software GPU.
  // Keep every action and projection deadline independent of total runtime.
  test.setTimeout(process.env.CI ? 330_000 : 240_000);
  const production = Boolean(process.env.MTG_WEB_DIST);
  const counts = new Map<Page, { streams: number; posts: number }>();
  const { contexts, pages } = await startRulesPod(browser, livePod, 97249, { width: 1366, height: 768 },
    undefined, page => observeMoves(page, counts), async host => {
      await host.evaluate(search => window.history.replaceState(window.history.state, "", "/" + search),
        production ? "?tabletop=1&compare=1" : "?compare=1");
    }, ["/", "/tabletop", "/", "/"], undefined, clickMove, "default");
  const [host, peer] = pages;
  try {
    await requireManualPriority(pages);
    const land = landOffer(host);
    await driveTo(pages, land, info, "Reach the host’s first land offer");
    const game = host.locator(".game-shell");
    const compare = host.getByTestId("table-comparison");
    if (production) await expect(compare).toHaveCount(0);
    else {
      await expect(compare).toBeVisible();
      await expect(compare).toHaveAttribute("inert", "");
      await expect(compare).toHaveAttribute("aria-hidden", "true");
      await expect(compare.locator("a, button, input, [tabindex]")).toHaveCount(0);
    }
    const compareA = compare.locator('[data-seat="A"]');
    const hostBoard = host.getByTestId("own-battlefield");
    const peerBoard = peer.getByTestId("player-A").locator("[data-permanent-count]");
    const before = Number(await hostBoard.getAttribute("data-permanent-count"));
    const hostCount = counts.get(host)!;
    const streams = hostCount.streams;
    expect(streams).toBe(1);
    const posts = hostCount.posts;
    const gameId = await game.getAttribute("data-game-id");
    const initial = await viewRevision(host);
    const switcher = host.getByTestId("switch-table-renderer");
    await switcher.click();
    await expect(game).toHaveAttribute("data-tabletop", "true");
    await expect(game).toHaveAttribute("data-game-id", gameId!);
    await expect(switcher).toHaveCount(0);
    const turnBar = host.getByTestId("turn-status");
    const phase = turnBar.locator("[aria-current='step']");
    await expect(phase).toBeFocused();
    await expect(turnBar.getByText("In progress", { exact: true })).toHaveCount(0);
    await expect(turnBar.getByTestId("open-table-command-palette")).toHaveCount(0);
    const rewind = turnBar.getByRole("button", { name: "Rewind", exact: true });
    const [phaseBox, rewindBox] = await Promise.all([phase.boundingBox(), rewind.boundingBox()]);
    expect(Math.abs(phaseBox!.y + phaseBox!.height / 2 - rewindBox!.y - rewindBox!.height / 2)).toBeLessThan(4);
    await expect(host.getByTestId("decision-panel")).toBeVisible();
    if (!production) await expect(compare).toHaveAttribute("data-view-revision", String(initial));
    expect(hostCount.posts).toBe(posts);
    expect(hostCount.streams).toBe(streams);
    await clickMove(host, fanOffer(host, "Mountain"));
    await expect(hostBoard).toHaveAttribute("data-permanent-count", String(before + 1));
    if (!production) await expect(compareA).toHaveAttribute("data-permanent-count", String(before + 1));
    await expect(peerBoard).toHaveAttribute("data-permanent-count", String(before + 1));
    if (!production) await expect(compare).toHaveAttribute("data-view-revision", String(await viewRevision(host)));
    expect(hostCount.streams).toBe(streams);
    expect(hostCount.posts).toBe(posts + 1);
    const openChat = (page: Page) => page.getByTestId("turn-status").locator("summary").filter({ hasText: /^Chat$/ });
    await peer.bringToFront();
    await openChat(peer).click();
    await expect(peer.getByText("No messages yet", { exact: true })).toBeVisible();
    await host.bringToFront();
    await openChat(host).click();
    const draft = host.getByRole("textbox", { name: "Chat message" });
    await draft.fill("Ready when you are.");
    await host.getByRole("button", { name: "Send", exact: true }).click();
    await expect(host.getByRole("list", { name: "Chat messages" }).getByText("Ready when you are.")).toBeVisible();
    await peer.bringToFront();
    await expect(peer.getByRole("list", { name: "Chat messages" }).getByText("Ready when you are.")).toBeVisible();
    expect(hostCount.posts).toBe(posts + 1);
    await host.bringToFront();
    await host.evaluate(() => {
      const url = new URL(window.location.href);
      url.searchParams.delete("compare");
      window.history.replaceState(window.history.state, "", url);
    });
    await openChat(host).click();
    // Leaving the comparison changes the available hand width. Focus the
    // live slot before the two clicks so its centre is stable on slow GPUs.
    const memnite = fanOffer(host, "Memnite");
    await memnite.focus();
    await expect(memnite).toHaveAttribute("data-raised", "true");
    await clickMove(host, memnite);
    await expect(compare).toHaveCount(0);
    expect(hostCount.posts).toBe(posts + 2);

    await host.getByTestId("open-game-menu").click();
    await host.getByRole("button", { name: "Table settings", exact: true }).click();
    await host.locator("summary").filter({ hasText: /^Detach boards$/ }).click();
    for (const seat of ["C", "D"]) await host.getByRole("checkbox", { name: "Seat " + seat, exact: true }).check();
    host.context().once("page", popup => observeMoves(popup, counts));
    const openBoards = host.waitForEvent("popup");
    await host.getByRole("button", { name: "Open detached boards" }).click();
    const detached = await openBoards;
    const remoteBoards = detached.getByRole("region", { name: "Detached opponent battlefields" });
    for (const seat of ["C", "D"]) {
      await expect(remoteBoards.getByTestId("player-" + seat)).toBeVisible();
      await expect(host.getByTestId("battlefield-" + seat)).toHaveCount(0);
    }
    await detached.close();
    for (const seat of ["C", "D"]) await expect(host.getByTestId("battlefield-" + seat)).toBeVisible();
    await expect(game).toHaveAttribute("data-game-id", gameId!);
    expect(counts.get(detached)).toEqual({ streams: 0, posts: 0 });
    expect(hostCount.streams).toBe(streams);
    expect(hostCount.posts).toBe(posts + 2);

    if (process.env.MTG_TABLETOP_EVIDENCE_DIR) {
      const permanent = host.locator("button[data-scene-key]").and(host.getByRole("button", { name: "Inspect Memnite", exact: true }));
      await driveTo(pages, permanent, info, "Resolve Memnite onto the battlefield");
      const hold = turnBar.getByTestId("hold-priority-toggle");
      if (await hold.getAttribute("aria-pressed") === "true") await hold.click();
      await expect(hold).toHaveText("Hold priority");
      for (const [width, height] of [[1366, 768], [2540, 1429], [3160, 1975], [1920, 1080]]) {
        await host.setViewportSize({ width, height });
        await expect(permanent).toBeVisible();
        expect(await turnBar.getByTestId("phase-rail").evaluate(rail => rail.scrollWidth <= rail.clientWidth)).toBe(true);
        await captureConnected(host, info, "meridian-live");
      }
      await openChat(host).click();
      await expect(host.getByRole("list", { name: "Chat messages" }).getByText("Ready when you are.")).toBeVisible();
      await captureConnected(host, info, "meridian-live-chat");
    }
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});

test("@browser-rules @T06 @T19 keeps the printed board playable while the 3D module loads", async ({ browser }, info) => {
  test.setTimeout(180_000);
  let releaseScene = () => {};
  const pendingScene = new Promise<void>(resolve => { releaseScene = resolve; });
  const counts = new Map<Page, { streams: number; posts: number }>();
  const { contexts, pages } = await startPlaytestPod(browser, impulseDuel, 6710, { width: 1366, height: 768 },
    undefined, page => observeMoves(page, counts), async host => {
      await serveOfflinePrints(host, "Mountain");
      await host.route(/\/(?:assets\/BoardCanvas-[^/?]+\.js|src\/tabletop\/scene\/BoardCanvas\.tsx)(?:\?|$)/, async route => {
        await pendingScene;
        await route.continue();
      });
    }, ["/tabletop", "/"]);
  const [host] = pages;
  try {
    await requireManualPriority(pages);
    const field = host.getByTestId("meridian-field");
    const canvas = field.locator("canvas");
    const match = await host.locator(".game-shell").getAttribute("data-game-id");
    const count = counts.get(host)!;
    const land = fanOffer(host, "Mountain");
    await driveTo(pages, land, info, "Reach an issued land action while 3D is loading");
    await expect(field).toHaveAttribute("data-field-renderer", "dom");
    await expect(canvas).toHaveCount(0);
    const before = count.posts;
    await clickMove(host, land);
    const tile = field.getByRole("button", { name: "Inspect Mountain", exact: true });
    await expect(tile.locator("img")).toBeVisible();
    await expect.poll(() => tile.locator("img").evaluate((node: HTMLImageElement) => node.naturalWidth)).toBeGreaterThan(0);
    await tile.focus();
    const viewer = host.getByRole("region", { name: "Card viewer", exact: true });
    await expect(viewer.getByText("Mountain", { exact: true })).toBeVisible();
    const center = (await tile.boundingBox())!;
    await host.mouse.move(center.x + center.width / 2, center.y + center.height / 2);
    await host.mouse.down();
    try {
      releaseScene();
      await expect.poll(async () => (await canvas.boundingBox())?.width ?? 0).toBeGreaterThan(0);
      await expect(field).toHaveAttribute("data-field-renderer", "dom");
    } finally {
      await host.mouse.up();
    }
    await expect(field).toHaveAttribute("data-field-renderer", "webgl");
    await expect(tile).toBeVisible();
    await expect(viewer.getByText("Mountain", { exact: true })).toBeVisible();
    await expect(host.getByTestId("action-pass")).toBeEnabled();
    await expect(host.locator(".game-shell")).toHaveAttribute("data-game-id", match!);
    expect(count).toEqual({ streams: 1, posts: before + 1 });
  } finally {
    releaseScene();
    await Promise.all(contexts.map(context => context.close()));
  }
});

test("@browser-rules @T03 plays a physical land and an issued exile land without changing the physical hand count", async ({ browser }, info) => {
  test.setTimeout(240_000);
  const counts = new Map<Page, { streams: number; posts: number }>();
  const { contexts, pages } = await startRulesPod(browser, impulseDuel, 6710, { width: 1366, height: 768 },
    undefined, page => observeMoves(page, counts), undefined, ["/tabletop", "/"]);
  const [host, peer] = pages;
  try {
    await requireManualPriority(pages);
    const fan = host.getByTestId("tabletop-hand");
    const land = landOffer(host);
    const handLand = fan.getByRole("button", { name: /Mountain, A · Hand/ }).first();
    const hostBoard = host.getByTestId("own-battlefield");
    const peerBoard = peer.getByTestId("player-A").locator("[data-permanent-count]");
    const hostCount = counts.get(host)!;
    await driveTo(pages, land, info, "Reach the first physical-hand land offer");
    const before = hostCount.posts;
    await clickMove(host, handLand);
    await expect(hostBoard).toHaveAttribute("data-permanent-count", "1");
    await expect(peerBoard).toHaveAttribute("data-permanent-count", "1");
    await captureConnected(host, info, "connected-hand-land");
    expect(hostCount.posts).toBe(before + 1);
    await driveTo(pages, land, info, "Open the next land play");
    await clickMove(host, fan.getByRole("button", { name: /Mountain, A · Hand/ }).first());

    const impulse = fanOffer(host, "Reckless Impulse");
    await driveTo(pages, impulse, info, "Reach Reckless Impulse");
    await clickMove(host, impulse);
    const dock = host.getByRole("complementary", { name: "Card viewer, stack and activity" });
    await expect(dock.getByTestId("stack-panel")).toBeVisible();
    await expect(dock.getByRole("region", { name: "Card viewer", exact: true })).toBeVisible();
    await expect(dock.getByTestId("activity-panel")).toBeHidden();
    const exile = host.getByTestId("zone-A-exile");
    await driveTo(pages, host.locator('[data-testid="zone-A-exile"][aria-label="Exile 2"]'), info, "Resolve Reckless Impulse");
    await expect(exile).toHaveAttribute("aria-label", "Exile 2");
    await expect(dock.getByTestId("stack-panel")).toHaveCount(0);
    await expect(dock.getByRole("region", { name: "Card viewer", exact: true })).toBeVisible();
    const exiled = fan.getByRole("button", { name: /Mountain, A · Exile/ });
    // The permission survives between priority windows and after using the turn's land play.
    const playableExile = exiled.and(fan.locator("button[data-playable]"));
    await expect(exiled).toHaveCount(2);
    await expect(playableExile).toHaveCount(0);
    await driveTo(pages, playableExile.first(), info, "Reach the next issued exile land");
    await expect(exiled).toHaveCount(2);
    const [firstOffer, secondOffer] = await Promise.all([exiled.first().boundingBox(), exiled.last().boundingBox()]);
    expect(firstOffer!.y).toBe(secondOffer!.y);
    expect((secondOffer!.x - firstOffer!.x) / firstOffer!.width).toBeCloseTo(.5, 2);
    await expect(exile).toHaveAttribute("data-playable", "true");
    await expect(exiled.first()).toHaveAttribute("data-playable", "true");
    await expect(peer.getByTestId("hand-zone-offers").getByText("Exile", { exact: true })).toHaveCount(0);
    const handSize = await fan.getAttribute("data-hand-count");
    const permanentCount = Number(await hostBoard.getAttribute("data-permanent-count"));
    const prior = hostCount.posts;
    await captureConnected(host, info, "connected-exile-offers");
    await clickMove(host, exiled.first(), { position: { x: firstOffer!.width / 4, y: firstOffer!.height / 2 } });
    await expect(exile).toHaveAttribute("aria-label", "Exile 1");
    await expect(hostBoard).toHaveAttribute("data-permanent-count", String(permanentCount + 1));
    await expect(peerBoard).toHaveAttribute("data-permanent-count", String(permanentCount + 1));
    await expect(exiled).toHaveCount(1);
    await expect(exiled).toHaveAccessibleDescription("Inspect only. No action available.");
    await expect(playableExile).toHaveCount(0);
    await expect(exile).not.toHaveAttribute("data-playable", "true");
    await expect(fan).toHaveAttribute("data-hand-count", handSize!);
    expect(hostCount.posts).toBe(prior + 1);
    await captureConnected(host, info, "connected-exile-land");

    const pass = host.getByTestId("action-pass");
    await driveTo(pages, pass, info, "Reach a live priority decision");
    const beforePass = hostCount.posts;
    await clickMove(host, pass);
    expect(hostCount.posts).toBe(beforePass + 1);
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});

test("@browser-rules @T05 shows private Flashback and Unearth prices beside the live hand", async ({ browser }, info) => {
  test.setTimeout(300_000);
  const deskName = "Mishra's Research Desk";
  const counts = new Map<Page, { streams: number; posts: number }>();
  const { contexts, pages } = await startRulesPod(browser, [
    { commander: "Mishra, Eminent One", cards: `1 Faithless Looting\n1 ${deskName}\n1 Sol Ring\n10 Mountain\n86 Swamp` },
    { commander: "Yargle and Multani", cards: "99 Swamp" },
  ], 6710, { width: 1366, height: 768 }, undefined, page => observeMoves(page, counts),
  host => serveOfflinePrints(host, "Faithless Looting", "Sol Ring"), ["/tabletop", "/"]);
  const [host, peer] = pages;
  try {
    await requireManualPriority(pages);
    const tray = host.getByTestId("decision-panel");
    const fan = host.getByTestId("tabletop-hand");
    const fromGraveyard = (name: string) => fan.getByRole("button", { name: new RegExp(`^${name}, A · Graveyard`) });
    async function play(name: string) {
      const card = fanOffer(host, name);
      await driveTo(pages, card, info, `Reach ${name} in the hand fan`);
      await clickMove(host, card);
    }
    async function revealOffer(name: string) {
      const card = fromGraveyard(name);
      await driveTo(pages, card.and(fan.locator("button[data-playable]")), info, `Reach the offered price for ${name}`);
      await expect(card).toBeVisible();
      await expect(peer.getByTestId("hand-zone-offers").getByText(name, { exact: true })).toHaveCount(0);
      return card;
    }
    await play("Mountain");
    await play("Faithless Looting");
    const discard = tray.getByTestId("contextual-decision");
    const submitDiscard = discard.getByTestId("submit-choice");
    await driveTo(pages, discard, info, "Resolve Faithless Looting");
    await discard.getByRole("checkbox", { name: deskName, exact: true }).check();
    await discard.getByRole("checkbox", { name: "Swamp", exact: true }).first().check();
    await clickMove(host, submitDiscard);

    await play("Swamp");
    const unearth = await revealOffer(deskName);
    const unearthPrice = unearth.getByTestId("card-offer-cost");
    await expect(unearthPrice).toBeVisible();
    await expect(unearthPrice.locator(".ms-1")).toHaveCount(1);
    await expect(unearthPrice.locator(".ms-r")).toHaveCount(1);
    await expect(unearth).toHaveAccessibleName(/1 generic mana red mana/);
    const [unearthMana, unearthFace] = await Promise.all([
      unearthPrice.boundingBox(), unearth.locator("[data-offer-face]").boundingBox(),
    ]);
    expect(unearthMana!.y + unearthMana!.height).toBeLessThanOrEqual(unearthFace!.y);
    await captureConnected(host, info, "meridian-unearth-offer");

    await play("Sol Ring");
    const flashback = await revealOffer("Faithless Looting");
    async function inspectPrintedCard(control: Locator, name: string, capture: string) {
      await expect(control).toBeVisible();
      await control.hover();
      const nearCursor = host.locator(".floating-card-preview[data-full-print]");
      await expect(nearCursor).toContainText(name);
      const image = nearCursor.locator(".inspector-art img");
      await expect.poll(() => image.evaluate((node: HTMLImageElement) =>
        node.complete && node.naturalWidth > 0)).toBe(true);
      const imageData = await image.evaluate(async (node: HTMLImageElement) => ({
        kind: (await fetch(node.currentSrc)).headers.get("content-type"),
        width: node.naturalWidth,
      }));
      expect(imageData.kind).toBe("image/webp");
      expect(imageData.width).toBeGreaterThanOrEqual(488);
      await expect.poll(() => image.evaluate(node => node.getBoundingClientRect().width)).toBeGreaterThan(300);
      await expect.poll(async () => {
        const box = (await nearCursor.boundingBox())!;
        return box.y + box.height;
      }).toBeLessThanOrEqual(host.viewportSize()!.height - 10);
      const viewer = host.getByRole("region", { name: "Card viewer", exact: true });
      const details = viewer.getByRole("region", { name: "Card details", exact: true });
      await expect(details).toContainText(name);
      await viewer.getByLabel("Card viewer contents").selectOption("both");
      const viewerPrint = details.locator(".inspector-art img");
      await expect.poll(async () => (await viewerPrint.boundingBox())?.width ?? 0).toBeGreaterThan(120);
      const [printed, frame] = await Promise.all([
        viewerPrint.boundingBox(), details.locator(".inspector-art").boundingBox(),
      ]);
      expect(printed!.y + printed!.height).toBeLessThanOrEqual(frame!.y + frame!.height);
      if (name === "Sol Ring") {
        const [rules, panel] = await Promise.all([
          details.getByLabel("Oracle text").boundingBox(), details.boundingBox(),
        ]);
        expect(rules!.y + rules!.height).toBeLessThanOrEqual(panel!.y + panel!.height);
      }
      if (host.viewportSize()!.width === 1366 && name === "Faithless Looting") {
        // Pin the graveyard card as a player would before crossing the land row.
        await viewer.getByRole("button", { name: "Pin card", exact: true }).press("Enter");
        await details.hover();
        await expect(nearCursor).toHaveCount(0);
        await expect(details).toContainText(name);
        await details.press("End");
        await expect.poll(() => details.evaluate(node => node.scrollHeight - node.clientHeight - node.scrollTop)).toBeLessThanOrEqual(1);
        const [rules, panel] = await Promise.all([
          details.getByLabel("Oracle text").boundingBox(), details.boundingBox(),
        ]);
        expect(rules!.y + rules!.height).toBeLessThanOrEqual(panel!.y + panel!.height);
        await details.press("Home");
        await expect.poll(() => details.evaluate(node => node.scrollTop)).toBe(0);
        const contents = viewer.getByRole("combobox", { name: "Card viewer contents" });
        await contents.selectOption("text");
        await expect(viewerPrint).toHaveCount(0);
        await expect(details.getByLabel("Oracle text")).toContainText("Draw two cards");
        await contents.selectOption("card");
        await expect(viewerPrint).toBeVisible();
        await expect(details.getByLabel("Oracle text")).toHaveCount(0);
        await details.getByRole("button", { name: "Show current details" }).click();
        await expect(contents).toHaveValue("both");
        await expect(details.getByLabel("Oracle text")).toContainText("Draw two cards");
        await viewer.getByRole("button", { name: "Unpin card", exact: true }).press("Enter");
        await control.hover();
        await expect(nearCursor).toContainText(name);
      }
      await captureConnected(host, info, capture);
    }
    const initialViewport = host.viewportSize()!;
    const desktopViewports = [initialViewport, { width: 1920, height: 1080 }, { width: 2540, height: 1429 }, { width: 3160, height: 1975 }];
    for (const [index, viewport] of desktopViewports.entries()) {
      if (index > 0) {
        await host.setViewportSize(viewport);
        await host.mouse.move(viewport.width / 2, 45);
        await expect.poll(() => host.evaluate(() => document.documentElement.scrollWidth)).toBe(viewport.width);
      }
      await inspectPrintedCard(host.getByRole("button", { name: "Inspect Sol Ring", exact: true }),
        "Sol Ring", "meridian-battlefield-card-hover");
      await inspectPrintedCard(host.getByTestId("zone-A-graveyard"), "Faithless Looting", "meridian-zone-card-hover");
    }
    await host.setViewportSize(initialViewport);
    await host.mouse.move(initialViewport.width / 2, 45);
    const flashbackPrice = flashback.getByTestId("card-offer-cost");
    await expect(flashbackPrice).toBeVisible();
    await expect(flashbackPrice.locator(".ms-cost")).toHaveCount(2);
    await expect(flashbackPrice.locator(".ms-2")).toHaveCount(1);
    await expect(flashbackPrice.locator(".ms-r")).toHaveCount(1);
    const activity = host.getByTestId("activity-panel").getByRole("list", { name: "Recent activity" });
    await expect(activity).toHaveCSS("max-height", "none");
    const buttons = host.getByTestId("decision-panel");
    const [logBox, buttonBox] = await Promise.all([activity.boundingBox(), buttons.boundingBox()]);
    expect(logBox!.y + logBox!.height).toBeGreaterThan(buttonBox!.y);
    await activity.evaluate(element => { element.scrollTop = element.scrollHeight; });
    const lastEntry = (await activity.getByRole("listitem").last().boundingBox())!;
    expect(lastEntry.y + lastEntry.height).toBeLessThanOrEqual(buttonBox!.y);
    await activity.evaluate(element => { element.scrollTop = 0; });
    await captureConnected(host, info, "meridian-flashback-offer");
    await flashback.hover();
    const raisedSpell = fan.locator('[data-offer-lift="raised"]');
    await expect(raisedSpell).toHaveAttribute("data-fan-face", (await flashback.getAttribute("data-card-ref"))!);
    await expect.poll(async () => (await raisedSpell.boundingBox())?.height ?? 0).toBeGreaterThan(265);
    // The outer lift reaches full size immediately. Its print and price
    // animate together, so compare their final positions in the same frame.
    await expect(raisedSpell.locator(".mana-text")).toBeVisible();
    await expect.poll(() => raisedSpell.evaluate(face => {
      const price = face.querySelector(".mana-text");
      if (!price || face.getAnimations({ subtree: true }).some(a => a instanceof CSSAnimation && a.animationName.includes("lift-offer") && a.playState === "running")) return false;
      return price.getBoundingClientRect().bottom < face.getBoundingClientRect().top;
    })).toBe(true);
    await captureConnected(host, info, "meridian-flashback-raised");

    const posts = counts.get(host)!.posts;
    await flashback.click();
    const cast = tray.getByTestId("choice-dialog");
    await expect(cast).toBeVisible();
    expect(counts.get(host)!.posts).toBe(posts);
    await clickMove(host, cast.getByTestId("submit-choice"));
    expect(counts.get(host)!.posts).toBe(posts + 1);
    await expect(flashback).toHaveCount(0);
  } finally {
    for (const context of contexts) await context.close();
  }
});

test("@browser-rules @T05 keeps a parked payment unavailable after its live spell target resolves", async ({ browser }, info) => {
  test.setTimeout(150_000);
  const counts = new Map<Page, { streams: number; posts: number }>();
  const { contexts, pages } = await startRulesPod(browser, [
    { commander: "Yargle and Multani", cards: "1 Sol Ring\n98 Swamp" },
    { commander: "Mishra, Eminent One", cards: "1 An Offer You Can't Refuse\n98 Island" },
  ], 323, { width: 1366, height: 768 }, undefined, page => observeMoves(page, counts),
  undefined, ["/", "/tabletop"]);
  const [caster, responder] = pages;
  try {
    await requireManualPriority(pages);
    const swamp = landOffer(caster);
    await driveTo(pages, swamp, info, "Reach the first land play");
    await clickMove(caster, swamp);
    const island = fanOffer(responder, "Island", "B");
    await driveTo(pages, island, info, "Reach the responding seat’s first land play");
    await clickMove(responder, island);
    const ring = caster.getByTestId("decision-panel").locator('[data-testid^="action-cast:"]').filter({ hasText: "Sol Ring" }).first();
    await driveTo(pages, ring, info, "Offer the Sol Ring cast");
    await clickMove(caster, ring);

    const counter = fanOffer(responder, "An Offer You Can't Refuse", "B");
    await driveTo(pages, counter, info, "Reach the counterspell offer");
    await responder.getByTestId("auto-mana-top-toggle").press("Enter");
    await expect(responder.getByTestId("auto-mana-top-toggle")).toHaveText("Manual mana");
    const before = counts.get(responder)!.posts;
    await counter.press("Enter");
    const draft = responder.getByTestId("public-action-draft");
    await responder.getByTestId("stack-panel").getByRole("button", { name: "Select Sol Ring" }).press("Enter");
    await expect(draft.getByText("1 selected", { exact: true })).toBeVisible();
    await draft.getByRole("button", { name: "Use manual mana" }).press("Enter");
    const parked = responder.locator(".manual-cast-draft");
    await expect(parked).toContainText("An Offer You Can't Refuse");
    expect(counts.get(responder)!.posts).toBe(before);

    const source = responder.getByTestId("own-battlefield").getByRole("button", { name: "Inspect Island", exact: true });
    await pressMove(responder, source);
    const paid = await projectedState(responder);
    expect(paid.players.B.mana.U).toBe(1);
    await expect(parked.getByRole("button", { name: "Resume cast" })).toBeEnabled();
    expect(counts.get(responder)!.posts).toBe(before + 1);

    await clickMove(responder, responder.getByTestId("action-pass"));
    await driveTo(pages, responder.getByTestId("action-pass"), info, "Return priority after Sol Ring resolves");
    const current = await projectedState(responder);
    expect(current.turn).toMatchObject({ seq: paid.turn.seq, phase: paid.turn.phase, step: paid.turn.step, priority: "B" });
    expect(current.stack).toHaveLength(0);
    expect(current.players.A.bf.some((card: { n: string }) => card.n === "Sol Ring")).toBe(true);
    await expect(counter).toHaveCount(0);
    await expect(parked.getByRole("button", { name: "Resume cast" })).toBeDisabled();
    await expect(parked).toContainText("This spell is unavailable in this priority window.");
    await expect(draft).toHaveCount(0);
    expect(counts.get(responder)!.posts).toBe(before + 2);
    await captureConnected(responder, info, "parked-cast-target-resolved");
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});

for (const viewport of [{ width: 390, height: 844 }, { width: 1440, height: 900 }]) {
  test(`@browser-rules @T05 keeps a live counterspell target list in view at ${viewport.width}×${viewport.height}`, async ({ browser }, info) => {
    test.setTimeout(150_000);
    const { contexts, pages } = await startRulesPod(browser, [
      { commander: "Yargle and Multani", cards: "1 Sol Ring\n98 Swamp" },
      { commander: "Mishra, Eminent One", cards: "1 An Offer You Can't Refuse\n98 Island" },
    ], 323, { width: 1440, height: 900 }, undefined, undefined, undefined, ["/tabletop", "/tabletop"]);
    const [caster, responder] = pages;
    try {
      await requireManualPriority(pages);
      for (const [page, name, seat] of [[caster, "Swamp", "A"], [responder, "Island", "B"], [caster, "Sol Ring", "A"]] as const) {
        const offer = fanOffer(page, name, seat);
        await driveTo(pages, offer, info, `Reach the ${name} offer`);
        await clickMove(page, offer);
      }

      const counter = fanOffer(responder, "An Offer You Can't Refuse", "B");
      await driveTo(pages, counter, info, "Reach the counterspell offer");
      await responder.getByTestId("auto-mana-top-toggle").press("Enter");
      await expect(responder.getByTestId("auto-mana-top-toggle")).toHaveText("Manual mana");
      await responder.setViewportSize(viewport);
      await counter.press("Enter");
      const draft = responder.getByTestId("public-action-draft");
      const panel = responder.getByTestId("decision-panel");
      const list = panel.getByRole("region", { name: "Eligible targets" });
      const listSwitch = draft.getByRole("button", { name: "Choose from list" });
      const boardSwitch = draft.getByRole("button", { name: "Choose on battlefield" });
      const cancel = draft.getByRole("button", { name: "Cancel", exact: true });
      const submit = draft.getByTestId("submit-choice");
      await listSwitch.press("Enter");
      const target = list.getByRole("checkbox", { name: "Sol Ring", exact: true });
      await expect(submit).toBeDisabled();
      await cancel.focus();
      await responder.keyboard.press("Tab");
      await expect(target).toBeFocused();
      await responder.keyboard.press("Space");
      await expect(target).toBeChecked();
      const summary = draft.getByTestId("optional-target-status");
      await expect(summary).toContainText("1 selected");
      await captureConnected(responder, info, "counterspell-list-selected");

      for (const control of [
        draft.getByRole("heading", { name: "Cast An Offer You Can't Refuse" }),
        draft.locator(".meridian-draft-source > p"),
        summary.getByText("Choose 1 target", { exact: true }),
        summary.getByText("1 selected", { exact: true }),
        list.getByText("Sol Ring", { exact: true }),
        target, boardSwitch, cancel, submit,
      ]) {
        await expect(control).toBeInViewport({ ratio: 0.99 });
        const bounds = await control.evaluate(element => {
          const rect = element.getBoundingClientRect();
          const panel = element.closest('[data-testid="decision-panel"]')!.getBoundingClientRect();
          return { left: rect.left - panel.left, right: panel.right - rect.right };
        });
        expect(bounds.left).toBeGreaterThanOrEqual(0);
        expect(bounds.right).toBeGreaterThanOrEqual(0);
      }
      expect(await responder.evaluate(() => document.documentElement.scrollWidth)).toBe(viewport.width);

      await boardSwitch.press("Enter");
      await expect(list).toBeHidden();
      await listSwitch.press("Enter");
      await expect(target).toBeChecked();
      await expect(submit).toHaveText("Cast spell");
      await pressMove(responder, submit);
      const stack = caster.getByTestId("stack-panel");
      const rows = stack.locator(".stack-row");
      await expect(rows).toHaveCount(2);
      await expect(rows.first()).toContainText("An Offer You Can't Refuse");
      await expect(rows.last()).toContainText("Sol Ring");
      await rows.first().getByRole("button", { name: "Trace An Offer You Can't Refuse" }).press("Enter");
      const trace = stack.getByTestId("stack-trace");
      await expect(trace.getByRole("button", { name: "Sol Ring · Stack #2", exact: true })).toBeVisible();
      await captureConnected(caster, info, `counterspell-trace-from-${viewport.width}`);
    } finally {
      await Promise.all(contexts.map(context => context.close()));
    }
  });
}

test("@browser-rules @T13 @T19 retries an accepted command once after context loss during an uncertain response", async ({ browser }, info) => {
  test.setTimeout(150_000);
  const { contexts, pages } = await startPlaytestPod(browser, impulseDuel, 6710, { width: 1366, height: 768 },
    undefined, undefined, undefined, ["/tabletop", "/"], undefined, clickMove, "quiet");
  const [host, peer] = pages;
  try {
    await requireManualPriority(pages);
    const offer = fanOffer(host, "Mountain");
    await driveTo(pages, offer, info, "Find an authoritative land offer");
    const field = host.getByTestId("own-battlefield");
    const observed = peer.getByTestId("player-A").locator("[data-permanent-count]");
    const before = Number(await field.getAttribute("data-permanent-count"));
    const fingerprints: string[] = [];
    const replayed: boolean[] = [];
    await host.route(/\/api\/v1\/games\/[a-f0-9]+\/commands$/, async route => {
      fingerprints.push(createHash("sha256").update(route.request().postData() ?? "").digest("hex"));
      const response = await route.fetch();
      const { receipt } = await response.json();
      expect(receipt.ok).toBe(true);
      replayed.push(receipt.replayed);
      if (fingerprints.length === 1) await route.abort("connectionreset");
      else await route.fulfill({ response });
    });
    await offer.click();
    await expect(offer).toHaveAttribute("aria-pressed", "true");
    expect(fingerprints).toEqual([]);
    await offer.click();
    const retry = host.getByTestId("command-retry").getByRole("button", { name: "Retry exact command" });
    await expect(retry).toBeVisible();
    await expect(field).toHaveAttribute("data-permanent-count", String(before + 1));
    await expect(observed).toHaveAttribute("data-permanent-count", String(before + 1));
    const count = await host.locator(".game-shell").getAttribute("data-command-count");
    const scene = host.getByTestId("meridian-field");
    await expect(scene).toHaveAttribute("data-field-renderer", "webgl");
    // The retained terrain can coexist with the WebGL canvas during recovery.
    const sceneCanvas = scene.locator("canvas:not([data-terrain-bridge])");
    await sceneCanvas.evaluate((element: HTMLCanvasElement) => {
      const loseContext = element.getContext("webgl2")?.getExtension("WEBGL_lose_context");
      if (loseContext) loseContext.loseContext();
      else element.dispatchEvent(new Event("webglcontextlost", { cancelable: true }));
    });
    await expect(scene).toHaveAttribute("data-field-renderer", "dom");
    await expect(retry).toBeVisible();
    await captureConnected(host, info, "meridian-command-retry");
    await retry.click();
    await expect.poll(() => [...replayed]).toEqual([false, true]);
    await expect(retry).toBeHidden();
    await expect(host.getByText("Delivery is uncertain. Retry the same move to recover its result.", { exact: true })).toHaveCount(0);
    expect(fingerprints[1]).toBe(fingerprints[0]);
    await expect(host.locator(".game-shell")).toHaveAttribute("data-command-count", count!);
    await expect(field).toHaveAttribute("data-permanent-count", String(before + 1));
    await expect(observed).toHaveAttribute("data-permanent-count", String(before + 1));
    await scene.getByRole("button", { name: "Retry 3D board" }).click();
    await expect(sceneCanvas).toBeVisible();
    await expect(scene.locator("[data-terrain-bridge]")).toHaveCount(0);
    await expect(scene).toHaveAttribute("data-field-renderer", "webgl");
    await expect(host.locator(".game-shell")).toHaveAttribute("data-command-count", count!);
  } finally {
    for (const context of contexts) await context.close();
  }
});

test("@browser-lifecycle @T07 a single commander remains readable and playable from the command well", async ({ browser }, info) => {
  test.setTimeout(180_000);
  const commander = "Isamaru, Hound of Konda";
  const { contexts, pages } = await startRulesPod(browser, [
    { commander, cards: "99 Plains" },
    { commander: "Yargle and Multani", cards: "99 Swamp" },
  ], 6710, { width: 1366, height: 768 }, undefined, undefined, undefined, ["/tabletop", "/"]);
  const [host] = pages;
  try {
    await requireManualPriority(pages);
    const land = fanOffer(host, "Plains");
    await driveTo(pages, land, info, "Reach the first main phase");
    await clickMove(host, land);
    const well = host.getByTestId("zone-A-command");
    await expect(well).toHaveAttribute("data-playable", "true");
    const gallery = host.getByRole("dialog", { name: "Command zone" });
    const card = gallery.getByRole("button", { name: commander, exact: true });
    await host.mouse.move(10, 10);
    for (const [width, height] of [[1366, 768], [3160, 1975], [390, 844]]) {
      await host.setViewportSize({ width, height });
      await well.press("Enter");
      await expect(card).toBeVisible();
      await expect(card).toHaveAttribute("data-playable", "true");
      await expect(card).toContainText("Commander tax +0");
      await expect(gallery).toBeInViewport({ ratio: 1 });
      const evidence = process.env.MTG_TABLETOP_EVIDENCE_DIR;
      if (evidence) await gallery.screenshot({ path: `${evidence}/command-zone-${width}.png`, animations: "disabled" });
      await expect(card).toHaveAccessibleDescription(/Commander tax \+0.*Action available/);
      const panel = (await gallery.boundingBox())!;
      expect((await card.boundingBox())!.width).toBeGreaterThan(panel.width * .85);
      expect(panel.height).toBeLessThan(panel.width);
      expect(await gallery.evaluate(element => element.scrollWidth - element.clientWidth)).toBeLessThanOrEqual(1);
      expect(await card.locator("small").evaluate(tax => tax.clientHeight / parseFloat(getComputedStyle(tax).lineHeight))).toBeLessThan(1.1);
      await host.keyboard.press("Escape");
      await expect(gallery).toBeHidden();
      await expect(well).toBeFocused();
    }
    await host.setViewportSize({ width: 1366, height: 768 });
    await well.press("Enter");
    await pressMove(host, card);
    await expect(gallery).toBeHidden();
    expect((await projectedState(host)).players.A.cmd).toHaveLength(0);
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});

test("@browser-lifecycle @T07 inspects each partner on the physical command well", async ({ browser }, info) => {
  test.setTimeout(150_000);
  const rograkh = "Rograkh, Son of Rohgahh";
  const prava = "Prava of the Steel Legion";
  const { contexts, pages } = await startPlaytestPod(browser, [
    { commander: rograkh, cards: "98 Plains" },
    { commander: "Yargle and Multani", cards: "99 Swamp" },
  ], 6710, { width: 1366, height: 768 }, undefined, undefined, async page => {
    await page.route(/\/api\/v1\/rooms\/[a-f0-9]+\/deck$/, async route => {
      const request = route.request();
      if (request.method() !== "PUT") return route.continue();
      await route.continue({
        headers: { ...request.headers(), "content-type": "application/json" },
        postData: JSON.stringify({
          name: "Partner deck",
          entries: [
            { name: rograkh, quantity: 1, board: "commander" },
            { name: prava, quantity: 1, board: "commander" },
            { name: "Plains", quantity: 98, board: "mainboard" },
          ],
        }),
      });
    });
  }, ["/tabletop", "/"], undefined, clickMove, "quiet");
  const [host] = pages;
  try {
    await requireManualPriority(pages);
    await expect(host.getByTestId("meridian-field").locator("canvas")).toBeVisible();
    const well = host.getByTestId("zone-A-command");
    await expect(well).toHaveAccessibleName("Command 2");
    const bounds = (await well.boundingBox())!;
    const viewer = host.getByRole("region", { name: "Card viewer", exact: true });
    const commanders = (await projectedState(host)).players.A.cmd as { n: string }[];
    expect(commanders.map(card => card.n).sort()).toEqual([prava, rograkh].sort());
    for (const [index, fraction] of [.25, .75, .25].entries()) {
      await host.mouse.move(bounds.x + bounds.width * fraction, bounds.y + bounds.height / 2);
      await expect(viewer.getByText(commanders[index % 2].n, { exact: true })).toBeVisible();
      await expect(host.locator(".floating-card-preview[data-full-print]")).toContainText(commanders[index % 2].n);
    }
    await host.mouse.move(700, 45);
    await expect(host.locator(".floating-card-preview")).toHaveCount(0);
    await captureConnected(host, info, "meridian-command-well");
    const match = host.locator(".game-shell");
    const commands = await match.getAttribute("data-command-count");
    await well.press("Enter");
    const gallery = host.getByRole("dialog", { name: "Command zone" });
    await expect(gallery.getByRole("button", { name: rograkh })).toContainText("Commander tax +0");
    await expect(gallery.getByRole("button", { name: prava })).toContainText("Commander tax +0");
    for (const commander of commanders) {
      const print = gallery.getByRole("button", { name: commander.n }).locator("img");
      await expect(print).toBeVisible();
      await expect.poll(() => print.evaluate(image => (image as HTMLImageElement).naturalWidth)).toBeGreaterThan(0);
    }
    const [panel, leftPreview, rightPreview, tax] = await Promise.all([
      gallery.boundingBox(),
      gallery.getByRole("button", { name: commanders[0].n }).locator("img").boundingBox(),
      gallery.getByRole("button", { name: commanders[1].n }).locator("img").boundingBox(),
      gallery.getByRole("button", { name: commanders[0].n }).getByText("Commander tax +0").boundingBox(),
    ]);
    expect(Math.abs(panel!.x - bounds.x)).toBeLessThan(2);
    expect(rightPreview!.x).toBeGreaterThanOrEqual(leftPreview!.x + leftPreview!.width);
    expect(leftPreview!.y).toBe(rightPreview!.y);
    expect(tax!.y + tax!.height).toBeLessThan(leftPreview!.y);
    await expect(host.locator(".floating-card-preview")).toHaveCount(0);
    await captureConnected(host, info, "meridian-command-partners");
    await gallery.getByRole("button", { name: commanders[1].n }).hover();
    await expect(gallery.locator(".floating-card-preview[data-full-print]")).toContainText(commanders[1].n);
    await expect(viewer.getByText(commanders[1].n, { exact: true })).toBeVisible();
    await host.keyboard.press("Escape");
    await expect(gallery).toBeHidden();
    await expect(well).toBeFocused();
    await expect(match).toHaveAttribute("data-command-count", commands!);
  } finally {
    for (const context of contexts) await context.close();
  }
});

test("@browser-lifecycle @T35 restores a pinned reference when hover leaves and updates the detached viewer", async ({ browser }, info) => {
  const counts = new Map<Page, { streams: number; posts: number }>();
  const { contexts, pages } = await startRulesPod(browser, impulseDuel, 6710, { width: 1366, height: 768 },
    undefined, page => observeMoves(page, counts), undefined, ["/tabletop", "/"]);
  const [host] = pages;
  try {
    await requireManualPriority(pages);
    await driveTo(pages, landOffer(host), info, "Open the first local priority window for inspection");
    const fan = host.getByTestId("tabletop-hand");
    const reckless = fan.getByRole("button", { name: /Reckless Impulse, A · Hand/ });
    const mountain = fan.getByRole("button", { name: /Mountain, A · Hand/ }).first();
    const viewer = host.getByRole("region", { name: "Card viewer", exact: true });
    const posts = counts.get(host)!.posts;
    await reckless.focus();
    await expect(viewer.getByText("Reckless Impulse", { exact: true })).toBeVisible();
    await host.keyboard.down("Alt");
    await mountain.hover();
    await expect(viewer.getByText("Locked", { exact: true })).toBeVisible();
    await expect(viewer.getByText("Reckless Impulse", { exact: true })).toBeVisible();
    await host.keyboard.up("Alt");
    await expect(viewer.getByText("Mountain", { exact: true })).toBeVisible();
    await reckless.hover();
    await viewer.getByRole("button", { name: "Pin card", exact: true }).click();
    await expect(viewer.getByRole("button", { name: "Unpin card" })).toBeVisible();

    const activity = host.getByTestId("activity-panel");
    const activityBefore = (await activity.boundingBox())!.height;
    const opening = host.waitForEvent("popup");
    await viewer.getByRole("button", { name: "Open in window" }).click();
    const detached = await opening;
    const detachedViewer = detached.getByTestId("card-inspector-expanded");
    await expect(detachedViewer.getByText("Reckless Impulse", { exact: true })).toBeVisible();
    await expect(viewer).toHaveCount(0);
    await expect.poll(async () => (await activity.boundingBox())!.height).toBeGreaterThan(activityBefore + 24);

    await mountain.hover();
    await expect(detachedViewer.getByText("Mountain", { exact: true })).toBeVisible();
    await host.mouse.move(8, 8);
    await expect(detachedViewer.getByText("Reckless Impulse", { exact: true })).toBeVisible();
    expect(counts.get(host)!.posts).toBe(posts);
    await captureConnected(host, info, "connected-pin-restored");
    await clickMove(host, mountain);
    const shell = host.locator(".game-shell");
    const field = host.getByTestId("own-battlefield");
    const landed = field.getByRole("button", { name: /Mountain/ });
    const slab = await landed.boundingBox();
    expect(slab).not.toBeNull();
    await host.mouse.move(slab!.x + slab!.width / 2, slab!.y + slab!.height / 2);
    await expect(detachedViewer.getByText("Mountain", { exact: true })).toBeVisible();
    await expect(shell.locator(".floating-card-preview")).toBeVisible();
    expect(counts.get(host)!.posts).toBe(posts + 1);
    await captureConnected(host, info, "connected-field-inspection");
    await detached.close();
    await expect(viewer.getByRole("button", { name: "Open in window" })).toBeVisible();
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});

test("@browser-rules @T06 uses a visible canvas slab for a real action and keeps the decision on fallback", async ({ browser }, info) => {
  test.setTimeout(180_000);
  const counts = new Map<Page, { streams: number; posts: number }>();
  const engine = new Map<Page, string[]>();
  const { contexts, pages } = await startPlaytestPod(browser, impulseDuel, 6710, { width: 1366, height: 768 },
    undefined, page => {
      observeMoves(page, counts);
      engine.set(page, []);
      page.on("request", request => {
        if (/BoardCanvas|react-three_fiber/.test(new URL(request.url()).pathname)) engine.get(page)?.push(request.url());
      });
    }, async host => {
      await serveOfflinePrints(host, "Mountain");
    }, ["/tabletop", "/"], undefined, clickMove, "quiet");
  const [host, classic] = pages;
  try {
    await requireManualPriority(pages);
    await driveTo(pages, landOffer(host), info, "Find a real Mountain offer");
    const scene = host.getByTestId("meridian-field");
    await expect(scene).toHaveAttribute("data-field-camera", "perspective");
    const canvas = scene.locator("canvas:not([data-terrain-bridge])");
    await expect(canvas).toBeVisible();
    expect(await canvas.evaluate(node => Boolean((node as HTMLCanvasElement).getContext("webgl2")))).toBe(true);
    const before = counts.get(host)!.posts;
    const opponent = scene.getByTestId("battlefield-B");
    const well = opponent.getByTestId("zone-B-exile");
    await expect(opponent.locator("[data-zone-well]")).toHaveCount(4);
    await expect(opponent.getByRole("button", { name: "Show all zones for seat B" })).toHaveCount(0);
    const [command, exile, library, grave] = await Promise.all(["command", "exile", "library", "graveyard"]
      .map(zone => opponent.getByTestId("zone-B-" + zone).boundingBox()));
    expect(command!.y).toBeLessThan(exile!.y);
    expect(exile!.y).toBeLessThan(library!.y);
    expect(Math.abs(grave!.y - library!.y)).toBeLessThan(2);
    expect(grave!.x).toBeGreaterThan(library!.x + library!.width);
    await expect(opponent.getByTestId("zone-B-graveyard")).toBeVisible();
    const restingBounds = await well.boundingBox();
    await well.hover();
    await expect(opponent.locator("[data-zone-well]")).toHaveCount(4);
    expect(await well.boundingBox()).toEqual(restingBounds);
    await opponent.getByTestId("zone-B-command").press("Enter");
    const remoteCommand = host.getByRole("dialog", { name: "Command zone" });
    await expect(remoteCommand).toBeVisible();
    await remoteCommand.getByRole("button", { name: "Close", exact: true }).click();
    await expect(remoteCommand).toBeHidden();
    await expect(opponent.getByTestId("zone-B-command")).toBeFocused();
    expect(counts.get(host)!.posts).toBe(before);

    const hand = host.getByTestId("tabletop-hand").getByRole("button", { name: /Mountain, A · Hand/ }).first();
    await clickMove(host, hand);
    const battlefield = host.getByTestId("own-battlefield");
    await expect(battlefield).toHaveAttribute("data-permanent-count", "1");
    const land = battlefield.getByRole("button", { name: "Inspect Mountain", exact: true });
    await expect(land).toBeVisible();
    const mana = host.getByTestId("auto-mana-top-toggle");
    if (await mana.getAttribute("aria-pressed") === "true") await mana.click();
    const landRef = await land.getAttribute("data-card-ref");
    const bounds = (await land.boundingBox())!;
    const point = { x: bounds.x + bounds.width / 2, y: bounds.y + bounds.height / 2 };
    const hit = await host.evaluate(({ x, y }) => document.elementFromPoint(x, y)?.tagName, point);
    expect(hit).toBe("CANVAS");
    const commandZone = await host.getByTestId("zone-A-command").boundingBox();
    await host.mouse.click(commandZone!.x + commandZone!.width / 2, commandZone!.y + commandZone!.height / 2);
    const chooser = host.getByRole("dialog", { name: "Command zone" });
    await expect(chooser).toBeVisible();
    await chooser.getByRole("button", { name: "Close", exact: true }).click();
    await expect(chooser).toBeHidden();
    expect(counts.get(host)!.posts).toBe(before + 1);
    await host.mouse.dblclick(point.x, point.y);
    await expect(battlefield.locator(`[data-card-ref="${landRef}"]`)).toHaveAttribute("data-tapped", "true");
    expect(counts.get(host)!.posts).toBe(before + 2);
    expect(engine.get(host)!.length).toBeGreaterThan(0);
    expect(engine.get(classic)).toHaveLength(0);
    const game = await host.locator(".game-shell").getAttribute("data-game-id");
    await captureConnected(host, info, "connected-3d-tapped");

    const desktopSize = host.viewportSize()!;
    await host.setViewportSize({ width: 3160, height: 1975 });
    await expect.poll(() => canvas.evaluate((board: HTMLCanvasElement) => {
      const pixels = board.clientWidth * board.clientHeight;
      const software = board.dataset.softwareRasterizer === "true";
      const budget = software ? 640_000 : 4_000_000;
      const scale = Math.max(software ? .625 : 1, Math.min(software ? 1.5 : 2, Math.sqrt(budget / pixels)));
      return pixels > 4_000_000 && Math.abs(board.width - board.clientWidth * scale) <= 1
        && Math.abs(board.height - board.clientHeight * scale) <= 1;
    })).toBe(true);
    await host.setViewportSize(desktopSize);

    await canvas.evaluate(node => {
      const element = node as HTMLCanvasElement;
      const extension = element.getContext("webgl2")?.getExtension("WEBGL_lose_context");
      if (extension) extension.loseContext();
      else element.dispatchEvent(new Event("webglcontextlost", { cancelable: true }));
    });
    await expect(scene).toHaveAttribute("data-field-renderer", "dom");
    const fallback = battlefield.locator(`[data-card-ref="${landRef}"][data-sideways]`);
    const printed = fallback.locator("img");
    await expect(printed).toHaveCSS("object-fit", "contain");
    await expect.poll(() => printed.evaluate(image => {
      const node = image as HTMLImageElement;
      const matrix = new DOMMatrixReadOnly(getComputedStyle(node).transform);
      const box = node.getBoundingClientRect();
      return node.complete && node.naturalWidth >= 488 && Math.abs(matrix.b) === 1 && box.width > box.height;
    })).toBe(true);
    await fallback.hover();
    await expect(host.locator(".floating-card-preview[data-full-print]")).toContainText("Mountain");
    await captureConnected(host, info, "connected-dom-tapped-print");
    await expect(host.locator(".game-shell")).toHaveAttribute("data-game-id", game!);
    await expect(host.getByTestId("decision-panel")).toBeVisible();
    expect(counts.get(host)!.posts).toBe(before + 2);
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});
