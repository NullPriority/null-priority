import { createHash } from "node:crypto";
import { expect, test, type WebSocketRoute } from "@playwright/test";
import path from "node:path";
import type { GameLifecycle, Room } from "../src/api";

test("recent activity filters authorized events and preserves reduced-motion outcome text", async ({ page }, info) => {
  const artPath = process.env.QUORUNE_COMBAT_ART_FIXTURES;
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.route("**/api/v1/**", (route) => route.fulfill({ status: 404, body: "Fixture route unavailable." }));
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
  await expect(filters).toBeHidden();
  await page.getByTestId("activity-panel").getByRole("button", { name: "Filters", exact: true }).click();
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
  await expect(activity).toContainText("No events match these filters.");
  await seat.selectOption("C");
  await action.selectOption("movement");
  await expect(activity).toContainText(/drew 1 card/i);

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

test("full-screen recent activity fits short desktop and phone views and hosts only a nonempty stack", async ({ page }) => {
  const roomId = "a".repeat(32);
  const gameId = "b".repeat(32);
  const guestId = "c".repeat(32);
  let stream: WebSocketRoute | undefined;
  const room: Room = { room_id: roomId, owner_guest_id: guestId, game_id: gameId, status: "active", spectator: false,
    format_profile: "commander_duel", seat_count: 2, seats: [] };
  const revealed = { id: "event-3-card-0", n: "Ash Barrens", t: "Land", cid: "01234567" };
  const discarded = { id: "event-4-card-0", n: "Ash Barrens", t: "Land", cid: "01234567" };
  const cause = { id: "event-4-card-1", n: "Wit's End", t: "Sorcery" };
  const events = [
    { id: 1, c: "turn.begin", a: "B", s: "Turn 1 began for B.", pub: true },
    { id: 2, c: "card.draw", a: "B", s: "B drew 1 card(s).", pub: true },
    { id: 3, c: "hand.reveal", a: "B", s: "Seat B revealed their hand (Ash Barrens).", pub: true, cards: [revealed] },
    { id: 4, c: "card.discard", a: "B", s: "Seat B discarded Ash Barrens into exile because of Wit's End controlled by Seat A.",
      pub: true, cards: [discarded, cause], source: { v: 1, kind: "spell", label: "Wit's End" } },
    { id: 5, c: "hand.look", a: "A", s: "Seat A looked privately at Seat B’s hand.",
      source: { v: 1, kind: "card", label: "PRIVATE-SOURCE" } },
    { id: 6, c: "combat.damage", a: null, s: "Seat A took 2 combat damage.",
      pub: true, source: { v: 2, kind: "permanent", label: "UNKNOWN-VERSION-SOURCE" } },
  ];
  const card = { id: "S1", cid: "30997b43", n: "Raging Goblin", kind: "spell", ctl: "B", targets: [] };
  const game = (revision: number): GameLifecycle => ({
    game_id: gameId, room_id: roomId, format_profile: "commander_duel", status: "active", state_revision: revision,
    seat: "A", spectator: false, role: "player", owner: true, can_stop: true, can_resume: false,
    created_at: "2026-11-28T12:00:00Z", updated_at: "2026-11-28T12:00:00Z", turn_sequence: 1,
    active_player: "B", phase: "precombat_main", step: "main", pending_principals: ["pilot:B"],
    winner: null, game_over: false, draw: false, pause_reason: null, commands: revision - 1, decisions: 0, events: events.length,
    persistence: { pending: false, pending_seconds: null, last_total_seconds: null,
      last_authoritative_seconds: null, last_derived_review_seconds: null },
  });
  function publish(revision: number, stack: typeof card[], principal = "pilot:A") {
    const spectator = principal === "spectator";
    const state = { game: { id: gameId }, players: { A: { in: spectator ? 0 : 1, life: 40 }, B: { in: 1, life: 40, turns_begun: 1 } },
      turn: { active: "B", phase: "precombat_main", priority: "B", step: "main", seq: 1 }, stack };
    const canonical = JSON.stringify(state, (_key, value: unknown) => {
      if (value === null || typeof value !== "object" || Array.isArray(value)) return value;
      const row = value as Record<string, unknown>;
      return Object.fromEntries(Object.keys(row).sort().map((key) => [key, row[key]]));
    });
    stream?.send(JSON.stringify({ type: "projection", game: game(revision), packet: {
      v: "3.0", mode: "full", principal, base: null, view_revision: revision, pkt: revision, decision: null,
      view: createHash("sha256").update(canonical).digest("hex").slice(0, 20), state,
      events: spectator ? events.filter((event) => event.pub) : events,
    } }));
  }
  await page.setViewportSize({ width: 1100, height: 570 });
  await page.addInitScript((id) => sessionStorage.setItem("commander-room", id), roomId);
  await page.route("**/api/v1/**", (route) => {
    switch (new URL(route.request().url()).pathname) {
      case "/api/v1/system": return route.fulfill({ json: { card_data: { ready: true } } });
      case "/api/v1/me": return route.fulfill({ json: { guest: { guest_id: guestId, display_name: "Fixture player", expires_at: "2099-01-01" } } });
      case "/api/v1/me/table-preferences": return route.fulfill({ json: { guest_id: guestId, preferences: {}, colors: null } });
      case "/api/v1/rooms/" + roomId: return route.fulfill({ json: { room } });
      case "/api/v1/games/" + gameId: return route.fulfill({ json: { game: game(1) } });
      case "/api/v1/games/" + gameId + "/events":
      case "/api/v1/games/" + gameId + "/events/history": return route.fulfill({ json: {
        events: events.filter((event) => event.pub).map((event) => ({ id: event.id, code: event.c, actor: event.a,
          summary: event.s, importance: 1, cards: event.cards, source: event.source })), next_after: 6, next_before: 1, has_more: false,
      } });
      default: return route.fulfill({ status: 404, body: "Fixture route unavailable." });
    }
  });
  await page.route("**/api/v1/cards/01234567/image?**", (route) => route.fulfill({
    contentType: "image/svg+xml",
    body: '<svg xmlns="http://www.w3.org/2000/svg" width="672" height="936"><rect width="672" height="936" fill="green"/></svg>',
  }));
  await page.routeWebSocket(`**/api/v1/games/${gameId}/stream`, (socket) => {
    stream = socket;
    publish(1, []);
  });
  await page.goto("/");
  const side = page.getByTestId("activity-panel");
  const open = side.getByRole("button", { name: "Full screen" });
  const sideFilters = side.getByRole("button", { name: "Filters", exact: true });
  await expect(side).toBeVisible();
  const recent = side.getByRole("list", { name: "Recent activity" });
  await expect(recent).toContainText("Looked privately at Seat B’s hand.");
  const discardRow = recent.getByRole("listitem").filter({ hasText: "Discarded Ash Barrens" });
  await expect(discardRow).toContainText("into exile");
  await expect(discardRow.getByRole("button", { name: "Wit's End" })).toBeVisible();
  await expect(discardRow.locator(".activity-source")).toHaveText("Wit's End");
  await expect(discardRow.locator(".activity-attribution")).toContainText("Seat B");
  const neutral = recent.getByRole("listitem").filter({ hasText: "Seat A took 2 combat damage." });
  await expect(neutral).toBeVisible();
  await expect(neutral.locator(".activity-attribution")).toHaveCount(0);
  await expect(recent).not.toContainText(/PRIVATE-SOURCE|UNKNOWN-VERSION-SOURCE/);
  await expect(recent.getByRole("listitem").filter({ hasText: "Revealed their hand" })
    .getByRole("button", { name: "Ash Barrens" })).toBeVisible();
  await expect(side.getByRole("separator", { name: "Resize recent activity" })).toBeVisible();
  await expect(sideFilters).toHaveAttribute("aria-expanded", "false");
  await sideFilters.click();
  await side.getByRole("combobox", { name: "Seat" }).selectOption("B");
  await sideFilters.click();
  await open.click();
  const full = page.getByRole("dialog", { name: "Complete game log" });
  const fullFilters = full.getByRole("button", { name: "Filters", exact: true });
  const activity = full.getByRole("list", { name: "Game events" });
  await expect(full).toBeVisible();
  await expect(full.getByRole("button", { name: "Back to table" })).toBeFocused();
  await expect(full.getByTestId("activity-fullscreen-stack")).toHaveCount(0);
  await fullFilters.click();
  await expect(full.getByRole("combobox", { name: "Seat" }).getByRole("option", { name: "No seat" })).toBeAttached();
  await expect(full.getByRole("combobox", { name: "Seat" })).toHaveValue("B");
  await expect(activity).toContainText(/drew 1 card/i);
  await activity.getByRole("button", { name: "Ash Barrens", exact: true }).first().hover();
  const hoverImage = full.locator(".activity-log-card-image");
  await expect(hoverImage).toBeVisible();
  await expect(hoverImage).toHaveAttribute("src", /size=normal&face=0&preview=true/);
  await expect(page.locator(".table-card-viewer")).toContainText("Ash Barrens");
  await full.getByRole("heading", { name: "Complete game log" }).hover();
  await expect(hoverImage).toHaveCount(0);

  publish(2, [card]);
  const stack = full.getByTestId("stack-panel");
  await expect(stack).toContainText("Next to resolve");
  await expect(stack).toContainText("Raging Goblin");
  await expect(page.getByTestId("stack-panel")).toHaveCount(1);
  await page.setViewportSize({ width: 390, height: 580 });
  await expect(full).toBeVisible();
  const before = (await activity.boundingBox())!;
  const stackBounds = (await stack.boundingBox())!;
  expect(before.height).toBeGreaterThan(80);
  expect(stackBounds.y).toBeGreaterThanOrEqual(before.y + before.height);
  expect(stackBounds.y + stackBounds.height).toBeLessThanOrEqual(580);
  expect(await full.evaluate((element) => element.scrollWidth)).toBeLessThanOrEqual(390);
  publish(3, []);
  await expect(full.getByTestId("activity-fullscreen-stack")).toHaveCount(0);
  await expect.poll(async () => (await activity.boundingBox())!.height).toBeGreaterThan(before.height);

  await page.setViewportSize({ width: 1100, height: 570 });
  await page.keyboard.press("Escape");
  await expect(full).toHaveCount(0);
  await expect(open).toBeFocused();
  await expect(side.getByRole("separator", { name: "Resize recent activity" })).toBeVisible();
  await expect(side.getByRole("combobox", { name: "Seat" })).toHaveValue("B");
  await page.setViewportSize({ width: 390, height: 580 });
  await page.getByTestId("open-game-menu").click();
  const menuEntry = page.getByTestId("open-recent-activity");
  await menuEntry.click();
  await expect(full).toBeVisible();
  await full.getByRole("button", { name: "Back to table" }).click();
  await expect(full).toHaveCount(0);
  await expect(menuEntry).toBeFocused();
  await menuEntry.click();
  await expect(full.getByRole("button", { name: "Full log", exact: true })).toHaveCount(0);
  const durableLog = full;
  await expect(durableLog.locator(".activity-source")).toHaveText("Wit's End");
  await expect(durableLog.getByRole("button", { name: "Wit's End" })).toBeVisible();
  await expect(durableLog.getByRole("button", { name: "Ash Barrens" })).toHaveCount(2);
  await expect(durableLog).not.toContainText("looked privately");
  await durableLog.getByRole("button", { name: "Back to table", exact: true }).click();
  await expect(durableLog).toHaveCount(0);

  await page.getByTestId("open-game-menu").click();
  await page.setViewportSize({ width: 1440, height: 900 });
  const seatPicker = side.getByRole("combobox", { name: "Seat" });
  if (!(await seatPicker.isVisible())) await sideFilters.press("Enter");
  await seatPicker.selectOption("");
  await expect(recent).toContainText("Looked privately at Seat B’s hand.");
  publish(4, [], "spectator");
  await expect(page.getByTestId("watch-mode")).toBeVisible();
  await expect(recent).toContainText("Discarded Ash Barrens");
  await expect(recent).not.toContainText("Looked privately");
});
