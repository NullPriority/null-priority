import { createHash } from "node:crypto";
import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import type { GameLifecycle } from "../src/api";
import { openGameMenu } from "./support/startup";

const roomId = "a".repeat(32);
const gameId = "b".repeat(32);
const guestId = "c".repeat(32);

async function observerTable(page: Page) {
  let stream: WebSocketRoute | undefined;
  const commands: unknown[] = [];
  const room = {
    room_id: roomId, owner_guest_id: guestId, game_id: gameId, status: "active",
    spectator: false, format_profile: "commander_review", seat_count: 4, seats: [],
  };
  const game: GameLifecycle = {
    game_id: gameId, room_id: roomId, format_profile: "commander_review", status: "active",
    state_revision: 1, seat: "B", spectator: false, role: "player", owner: true,
    created_at: "2026-11-28T12:00:00Z", updated_at: "2026-11-28T12:00:00Z", turn_sequence: 1,
    active_player: "A", phase: "precombat_main", step: "main", pending_principals: ["pilot:A"],
    winner: null, game_over: false, draw: false, pause_reason: null, commands: 0, decisions: 0, events: 0,
    can_stop: true, can_resume: false,
    persistence: { pending: false, pending_seconds: null, last_total_seconds: null,
      last_authoritative_seconds: null, last_derived_review_seconds: null },
  };
  await page.addInitScript((id) => sessionStorage.setItem("commander-room", id), roomId);
  await page.route("**/api/v1/**", async (route) => {
    switch (new URL(route.request().url()).pathname) {
      case "/api/v1/system": return route.fulfill({ json: { card_data: { ready: true } } });
      case "/api/v1/me": return route.fulfill({ json: { guest: { guest_id: guestId, display_name: "Fixture observer", expires_at: "2099-01-01" } } });
      case "/api/v1/me/table-preferences": return route.fulfill({ json: { guest_id: guestId, preferences: {}, colors: null } });
      case "/api/v1/rooms/" + roomId: return route.fulfill({ json: { room } });
      case "/api/v1/games/" + gameId: return route.fulfill({ json: { game } });
      case "/api/v1/games/" + gameId + "/commands": commands.push(route.request().postDataJSON()); break;
    }
    return route.fulfill({ status: 404, body: "Fixture route unavailable." });
  });
  await page.routeWebSocket(`**/api/v1/games/${gameId}/stream`, (socket) => { stream = socket; });
  await page.goto("/");
  await expect.poll(() => Boolean(stream)).toBe(true);
  const command = (seat: string) => ({ id: `${seat}-commander`, n: `Fixture commander ${seat}`, t: "Legendary Creature", p: 3, q: 3, cmd: 1 });
  const state = { game: { id: gameId }, players: {
    A: { life: 40, in: 1, bf: [
      { id: "A-land", n: "Fixture Mountain", t: "Basic Land — Mountain", tap: 1 },
      { id: "A-rock", n: "Fixture Sol Ring", t: "Artifact", tap: 1 },
      { id: "A-orni", n: "Fixture Ornithopter", t: "Artifact Creature", p: 0, q: 2 },
      { id: "A-mem", n: "Fixture Memnite", t: "Artifact Creature", p: 1, q: 1 },
      { id: "A-walk", n: "Fixture Walker", t: "Artifact Creature", p: 0, q: 3 },
    ], cmd: [command("A")] },
    B: { life: 40, in: 1, hand: Array.from({ length: 7 }, (_, i) => ({ id: `B-hand-${i}`, n: "Fixture Island", t: "Basic Land — Island" })), cmd: [command("B")] },
    C: { life: 40, in: 1, cmd: [command("C")] }, D: { life: 40, in: 1, cmd: [command("D")] },
  }, stack: [], turn: { active: "A", phase: "precombat_main", priority: "A", seq: 1, step: "main" } };
  const canonical = JSON.stringify(state, (_key, value: unknown) => {
    if (value === null || typeof value !== "object" || Array.isArray(value)) return value;
    const row = value as Record<string, unknown>;
    return Object.fromEntries(Object.keys(row).sort().map((key) => [key, row[key]]));
  });
  stream!.send(JSON.stringify({ type: "projection", game, packet: {
    v: "3.0", mode: "full", principal: "pilot:B", base: null, view_revision: 1, pkt: 1,
    view: createHash("sha256").update(canonical).digest("hex").slice(0, 20), decision: null, state,
  } }));
  await expect(page.locator(".game-shell").first()).toHaveAttribute("data-view-revision", "1");
  return commands;
}

test("@browser-lifecycle table card size scales full-face hand and opponent command cards within layout limits", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 720 });
  const commands = await observerTable(page);
  await openGameMenu(page);
  await page.getByRole("button", { name: "Table settings", exact: true }).click();
  const settings = page.getByTestId("table-settings");
  await settings.locator("summary").first().click();
  await settings.getByRole("slider", { name: "Hand panel height" }).fill("220");
  await page.getByTestId("open-game-menu").click();

  const divider = page.getByRole("separator", { name: "Resize hand and action panels" });
  await divider.press("Home");
  for (let step = 0; step < 4; step++) await divider.press("ArrowRight");
  await expect(divider).toHaveAttribute("aria-valuenow", "47");

  const slider = page.getByRole("slider", { name: "Table card size" }).first();
  const shell = page.locator(".game-shell");
  const hand = page.getByTestId("own-hand");
  const card = hand.locator('[data-card-ref="B-hand-0"]');
  const opponent = page.getByTestId("player-A");
  const commander = opponent.locator('[data-card-ref="A-commander"]');
  const creature = opponent.locator('[data-card-ref="A-orni"]');
  const lane = opponent.getByRole("group", { name: "Creatures", exact: true }).locator("[data-packed-battlefield]");
  const width = async (tile: typeof card) => (await tile.boundingBox())!.width;
  const setScale = async (scale: string) => {
    await slider.fill(scale);
    await expect(shell).toHaveCSS("--card-scale", scale);
  };

  await expect(page.getByTestId("hand-panel").locator(".hand-scroll")).not.toHaveClass(/art-focused/);
  expect(await hand.evaluate((track) => track.clientHeight)).toBeGreaterThan(102);
  await setScale("0.65");
  const smallHand = await width(card);
  const smallCommander = await width(commander);
  const smallCreature = await width(creature);
  const packed = await lane.evaluate((track) => ({
    height: Number.parseFloat(track.style.getPropertyValue("--packed-card-height")),
    available: track.clientHeight - Number.parseFloat(getComputedStyle(track).paddingBlockStart)
      - Number.parseFloat(getComputedStyle(track).paddingBlockEnd),
  }));
  expect(packed.available - packed.height).toBeGreaterThanOrEqual(24);
  expect(packed.available - packed.height).toBeLessThan(25);

  await setScale("1.6");
  await expect.poll(() => width(card)).toBeGreaterThan(smallHand + 2);
  await expect(divider).toHaveAttribute("aria-valuenow", "47");
  await expect.poll(() => width(commander)).toBeGreaterThan(smallCommander + 5);
  await expect.poll(() => width(creature)).toBeCloseTo(smallCreature);
  expect(await hand.evaluate((track) => track.scrollWidth)).toBeLessThanOrEqual(await hand.evaluate((track) => track.clientWidth) + 2);

  await page.getByRole("group", { name: "Battlefield views" }).getByRole("button", { name: "Seat A", exact: true }).click();
  await expect.poll(() => width(creature)).toBeGreaterThan(smallCreature);
  const focusedCreature = await width(creature);
  const largeFocusedCommander = await width(commander);
  await setScale("0.65");
  await expect.poll(() => width(commander)).toBeLessThan(largeFocusedCommander - 5);
  await expect.poll(() => width(creature)).toBeCloseTo(focusedCreature);
  await expect(shell).toHaveAttribute("data-view-revision", "1");
  expect(commands).toEqual([]);
});
