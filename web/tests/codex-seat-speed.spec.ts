import { createHash } from "node:crypto";
import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import type { CodexSeatSpeed, GameLifecycle, Room } from "../src/api.ts";

const roomId = "b".repeat(32);
const gameId = "c".repeat(32);
const hostId = "1".repeat(32);
const peerId = "2".repeat(32);

function packet(viewer: "A" | "C", revision: number, life: number) {
  const state = {
    game: { id: gameId },
    players: { A: { in: 1, life: 40 }, B: { in: 1, life }, C: { in: 1, life: 40 }, D: { in: 1, life: 40 } },
    turn: { active: "B", phase: "precombat_main", priority: "B", step: "main" },
  };
  return {
    v: "3.0", mode: "full", principal: "pilot:" + viewer, base: null,
    view: createHash("sha256").update(JSON.stringify(state)).digest("hex").slice(0, 20),
    state, view_revision: revision, pkt: revision, decision: null,
  };
}

function lifecycle(viewer: "A" | "C", revision: number, fastest: boolean, waiting: boolean): GameLifecycle {
  return {
    game_id: gameId, room_id: roomId, format_profile: "commander_multiplayer", status: "active",
    state_revision: revision, seat: viewer, spectator: false, role: "player", owner: viewer === "A",
    can_stop: viewer === "A", can_resume: false, created_at: "2026-11-28T12:00:00Z", updated_at: "2026-11-28T12:00:00Z",
    turn_sequence: 1, active_player: "B", phase: "precombat_main", step: "main",
    pending_principals: [waiting ? "pilot:B" : "pilot:" + viewer], winner: null, game_over: false, draw: false,
    pause_reason: null, commands: revision - 1, decisions: 0, events: 0,
    persistence: { pending: false, pending_seconds: null, last_total_seconds: null, last_authoritative_seconds: null,
      last_derived_review_seconds: null },
    ...(viewer === "A" && { codex_seats: speeds(fastest) }),
  };
}

function speeds(fastest: boolean): CodexSeatSpeed[] {
  return [
    { seat: "B", ultrafast: fastest, ultrafast_available: true },
    { seat: "D", ultrafast: false, ultrafast_available: false },
  ];
}

function sendProjection(socket: WebSocketRoute, viewer: "A" | "C", revision: number, life: number, fastest: boolean, waiting: boolean) {
  socket.send(JSON.stringify({ type: "projection", packet: packet(viewer, revision, life), game: lifecycle(viewer, revision, fastest, waiting) }));
}

async function attach(page: Page, viewer: "A" | "C", started: boolean, readSpeed: () => boolean,
  patchSpeed: (scope: string, value: boolean) => void) {
  const guestId = viewer === "A" ? hostId : peerId;
  let gameReads = 0;
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.addInitScript(({ id }) => {
    sessionStorage.setItem("commander-room", id);
    document.cookie = "commander_csrf=fixture-csrf; Path=/";
  }, { id: roomId });
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const deck = { deck_id: "d".repeat(32), name: "Ready list", deck_list_fingerprint: "a".repeat(64),
      format_legality: { status: "legal", issue_count: 0, issues: [] } };
    if (path === "/api/v1/system") return route.fulfill({ json: { card_data: { ready: true } } });
    if (path === "/api/v1/me") return route.fulfill({ json: { guest: { guest_id: guestId, display_name: "Fixture player", expires_at: "2099-01-01" } } });
    if (path === "/api/v1/me/decks") return route.fulfill({ json: { decks: [] } });
    if (path === "/api/v1/me/table-preferences") return route.fulfill({ json: { guest_id: guestId, preferences: {}, colors: null } });
    if (path === "/api/v1/rooms/" + roomId) {
      const room: Room = { room_id: roomId, owner_guest_id: hostId, status: started ? "started" : "open",
        game_id: started ? gameId : null, format_profile: "commander_multiplayer", seat_count: 4, spectator: false,
        seats: ["A", "B", "C", "D"].map((seat) => {
          const codex = speeds(readSpeed()).find((row) => row.seat === seat);
          return { seat, guest_id: seat === "A" ? hostId : seat === "C" ? peerId : null,
            mine: seat === viewer, ready: true, display_name: codex ? "Codex " + seat : "Player " + seat, deck,
            ...(codex && { codex: true, ...(viewer === "A" && { codex_speed: {
              ultrafast: codex.ultrafast, ultrafast_available: codex.ultrafast_available,
            } }) }),
          };
        }),
      };
      return route.fulfill({ json: { room } });
    }
    if (path === "/api/v1/rooms/" + roomId + "/codex-seats") {
      return route.fulfill({ json: { enabled: true, connected: true, models: [], default_call_limit: 10, max_call_limit: 20 } });
    }
    if (path === "/api/v1/games/" + gameId) {
      gameReads++;
      return route.fulfill({ json: { game: lifecycle(viewer, 1, readSpeed(), true) } });
    }
    const speed = /^\/api\/v1\/(games|rooms)\/([0-9a-f]{32})\/codex-seats\/B\/speed$/.exec(path);
    if (speed) {
      expect(viewer).toBe("A");
      expect(await request.headerValue("x-csrf-token")).toBe("fixture-csrf");
      expect(request.method()).toBe("PATCH");
      const body = request.postDataJSON();
      expect(body).toEqual({ ultrafast: !readSpeed() });
      expect(speed[2]).toBe(started ? gameId : roomId);
      patchSpeed(speed[1], body.ultrafast);
      return route.fulfill({ json: { seat: "B", ultrafast: body.ultrafast } });
    }
    return route.fulfill({ status: 404, json: { detail: "Fixture route unavailable." } });
  });
  return () => gameReads;
}

test("host speed changes while the game board keeps following the existing stream", async ({ page, browser }) => {
  let ultrafast = false;
  const calls: string[] = [];
  const read = await attach(page, "A", true, () => ultrafast, (scope, value) => { calls.push(scope); ultrafast = value; });
  let hostStream: WebSocketRoute | undefined;
  await page.routeWebSocket("**/api/v1/games/" + gameId + "/stream", (socket) => {
    hostStream = socket;
    sendProjection(socket, "A", 1, 40, ultrafast, true);
  });
  await page.goto("/");
  await expect(page.getByText("Waiting for Codex seat B", { exact: true })).toBeVisible();
  await page.getByTestId("open-game-menu").click();
  const toggle = page.getByRole("button", { name: "Ultrafast for Codex seat B" });
  await expect(toggle).toHaveAttribute("aria-pressed", "false");
  await expect(page.getByText("Speed changes apply to the next Codex request.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Ultrafast for Codex seat D" })).toHaveCount(0);
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-pressed", "true");
  expect(calls).toEqual(["games"]);
  const initialReads = read();
  expect(hostStream).toBeDefined();
  sendProjection(hostStream!, "A", 2, 37, ultrafast, false);
  await expect(page.locator(".game-shell")).toHaveAttribute("data-view-revision", "2");
  await expect(page.getByTestId("player-B").locator('[aria-label="37 life"]')).toBeVisible();
  await expect(page.getByText("Waiting for Codex seat B", { exact: true })).toHaveCount(0);
  await expect(toggle).toHaveAttribute("aria-pressed", "true");
  expect(read()).toBe(initialReads);

  const peer = await browser.newPage();
  try {
    await attach(peer, "C", true, () => ultrafast, () => { throw new Error("Peer attempted to change speed"); });
    await peer.routeWebSocket("**/api/v1/games/" + gameId + "/stream", (socket) =>
      sendProjection(socket, "C", 2, 37, ultrafast, false));
    await peer.goto("/");
    await expect(peer.locator(".game-shell")).toHaveAttribute("data-view-revision", "2");
    await peer.getByTestId("open-game-menu").click();
    await expect(peer.getByRole("region", { name: "Codex speed" })).toHaveCount(0);
  } finally {
    await peer.close();
  }
});

test("host can change an assigned Codex seat's speed in an open room", async ({ page }) => {
  let ultrafast = true;
  const calls: string[] = [];
  await attach(page, "A", false, () => ultrafast, (scope, value) => { calls.push(scope); ultrafast = value; });
  await page.goto("/");
  await page.getByText("Codex seat speeds", { exact: true }).click();
  const control = page.getByRole("button", { name: "Ultrafast for Codex seat B" });
  await expect(control).toHaveAttribute("aria-pressed", "true");
  await control.click();
  await expect(control).toHaveAttribute("aria-pressed", "false");
  await expect(page.getByRole("button", { name: "Ultrafast for Codex seat D" })).toHaveCount(0);
  expect(calls).toEqual(["rooms"]);
});
