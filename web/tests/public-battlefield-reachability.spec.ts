import { createHash } from "node:crypto";
import { expect, test, type Locator } from "@playwright/test";
import type { GameLifecycle, Room } from "../src/api";

test("@browser-rules public battlefield cards and the revealed library remain reachable on short tables", async ({ page }, info) => {
  const roomId = "1".repeat(32);
  const gameId = "2".repeat(32);
  const guestId = "3".repeat(32);
  const room: Room = { room_id: roomId, owner_guest_id: guestId, game_id: gameId, status: "active",
    spectator: false, format_profile: "commander_duel", seat_count: 2, seats: [] };
  const game: GameLifecycle = {
    game_id: gameId, room_id: roomId, format_profile: "commander_duel", status: "active", state_revision: 1,
    seat: "B", spectator: false, role: "player", owner: true, can_stop: true, can_resume: false,
    created_at: "2026-11-28T12:00:00Z", updated_at: "2026-11-28T12:00:00Z", turn_sequence: 1,
    active_player: "A", phase: "precombat_main", step: "main", pending_principals: ["pilot:A"],
    winner: null, game_over: false, draw: false, pause_reason: null, commands: 0, decisions: 0, events: 0,
    persistence: { pending: false, pending_seconds: null, last_total_seconds: null,
      last_authoritative_seconds: null, last_derived_review_seconds: null },
  };
  const card = (id: string, n: string, t: string) => ({ id, n, t });
  const reveal = card("A-reveal", "Glass Meridian", "Artifact");
  const tapped = { ...card("A-land-1", "Amber Terraces", "Land"), tap: true };
  const upright = card("A-land-2", "Slate Ravine", "Land");
  const state = {
    game: { id: gameId },
    players: {
      A: { bf: [tapped, upright, card("A-support-1", "Copper Compass", "Artifact"),
        card("A-support-2", "Marble Oriel", "Artifact")],
        cmd: [card("A-cmd", "Warden of the Terraces", "Legendary Creature")],
        hand_n: 4, in: 1, known_top: [reveal], lib_n: 77, life: 39 },
      B: { bf: [], cmd: [card("B-cmd", "Keeper of the Ravine", "Legendary Creature")],
        hand: Array.from({ length: 7 }, (_, index) => card("B-hand-" + index, "Fog Script " + index, "Instant")),
        hand_n: 7, in: 1, lib_n: 73, life: 40 },
    },
    turn: { active: "A", phase: "precombat_main", priority: "A", seq: 1, step: "main" },
  };
  const canonical = JSON.stringify(state, (_key, value: unknown) => {
    if (value === null || typeof value !== "object" || Array.isArray(value)) return value;
    const row = value as Record<string, unknown>;
    return Object.fromEntries(Object.keys(row).sort().map((key) => [key, row[key]]));
  });
  await page.addInitScript((id) => sessionStorage.setItem("commander-room", id), roomId);
  await page.route("**/api/v1/**", (route) => {
    switch (new URL(route.request().url()).pathname) {
      case "/api/v1/system": return route.fulfill({ json: { card_data: { ready: true } } });
      case "/api/v1/me": return route.fulfill({ json: { guest: {
        guest_id: guestId, display_name: "Fixture player B", expires_at: "2099-01-01",
      } } });
      case "/api/v1/me/table-preferences": return route.fulfill({ json: { guest_id: guestId, preferences: {}, colors: null } });
      case "/api/v1/rooms/" + roomId: return route.fulfill({ json: { room } });
      case "/api/v1/games/" + gameId: return route.fulfill({ json: { game } });
      default: return route.fulfill({ status: 404, json: { detail: "Fixture route unavailable." } });
    }
  });
  await page.routeWebSocket("**/api/v1/games/" + gameId + "/stream", (socket) => {
    socket.send(JSON.stringify({ type: "projection", game, packet: {
      v: "3.0", mode: "full", principal: "pilot:B", base: null, view_revision: 1, pkt: 1, decision: null,
      state, view: createHash("sha256").update(canonical).digest("hex").slice(0, 20),
    } }));
  });
  const measurements: Record<string, unknown> = {};
  async function record(locator: Locator, name: string) {
    measurements[name] = await locator.evaluate((element) => {
      const chain = [];
      for (let current: Element | null = element; current; current = current.parentElement) {
        const style = getComputedStyle(current);
        chain.push({ className: current.className, bounds: current.getBoundingClientRect().toJSON(),
          clientHeight: current.clientHeight, scrollHeight: current.scrollHeight, overflow: style.overflow });
        if (current.classList.contains("game-shell")) break;
      }
      return chain;
    });
  }

  async function expectLand(card: Locator, tapped: boolean) {
    await expect(card).toHaveAttribute("data-tapped", String(tapped));
    await expect(card).toBeInViewport({ ratio: .95, timeout: 3000 });
    const face = card.locator(".battlefield-printed-face");
    await expect(face).toHaveCSS("rotate", tapped ? "90deg" : "none");
    const frame = await card.locator(".battlefield-card-art").boundingBox();
    expect(frame!.width / frame!.height).toBeCloseTo(tapped ? 88 / 63 : 63 / 88, 2);
  }

  await page.setViewportSize({ width: 1600, height: 900 });
  await page.goto("/");
  const board = page.getByTestId("player-A");
  const tappedCard = board.getByRole("button", { name: "Inspect " + tapped.n, exact: true });
  const uprightCard = board.getByRole("button", { name: "Inspect " + upright.n, exact: true });
  const library = page.getByTestId("zone-A-library");
  try {
    for (const [width, height] of [[1600, 900], [1366, 650], [900, 520]]) {
      await test.step(width + "×" + height, async () => {
        await page.setViewportSize({ width, height });
        if (height === 520) {
          const views = page.getByRole("group", { name: "Battlefield views" });
          await expect(views.getByRole("button", { name: "Your board", exact: true })).toHaveAttribute("aria-pressed", "true");
          const opponent = views.getByRole("button", { name: "Seat A", exact: true });
          await expect(opponent).toBeInViewport({ ratio: 1 });
          await opponent.click();
        }
        await record(tappedCard, width + "x" + height + " tapped land");
        await expectLand(tappedCard, true);
        await expectLand(uprightCard, false);
        await expect(library).toBeInViewport({ ratio: 1 });
        await library.click({ timeout: 5000 });
        const drawer = page.getByRole("dialog", { name: /^Library/ });
        const visible = drawer.locator(".zone-card-grid .card-tile");
        await expect(visible).toHaveCount(1);
        await expect(visible).toContainText(reveal.n);
        await expect(visible).toBeInViewport({ ratio: .95 });
        const close = drawer.getByRole("button", { name: "Close" });
        await expect(close).toBeInViewport({ ratio: 1 });
        await close.click({ timeout: 5000 });
        await expect(drawer).toHaveCount(0);
      });
    }
  } finally {
    await info.attach("public-battlefield-layout", { body: JSON.stringify(measurements), contentType: "application/json" });
  }
});
