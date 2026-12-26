import { createHash } from "node:crypto";
import { expect, test, type WebSocketRoute } from "@playwright/test";
import type { GameLifecycle, Room } from "../src/api.ts";

const roomId = "9".repeat(32);
const gameId = "6".repeat(32);
const guestId = "8".repeat(32);
const gamePath = "/api/v1/games/" + gameId;

const lifecycle: GameLifecycle = {
  game_id: gameId, room_id: roomId, format_profile: "commander_multiplayer",
  status: "active", state_revision: 1, seat: null, spectator: true, role: "spectator",
  owner: false, can_stop: false, can_resume: false,
  created_at: "2026-11-29T12:00:00Z", updated_at: "2026-11-29T12:00:00Z",
  turn_sequence: 2, active_player: "A", phase: "precombat_main", step: "main",
  pending_principals: ["pilot:A"], winner: null, game_over: false, draw: false,
  pause_reason: null, commands: 1, decisions: 1, events: 0,
  persistence: { pending: false, pending_seconds: null, last_total_seconds: null, last_authoritative_seconds: null,
    last_derived_review_seconds: null },
};

const chosen = {
  id: "S3", kind: "activated_ability", ctl: "B", n: "Public engine", label: "Public engine — effect",
  targets: ["D1"],
  trace: { source: { ref: "B1", label: "Public engine" }, origin: "battlefield", paid: { mana: { U: 2 }, life: 1 } },
};
const other = {
  id: "S2", kind: "spell_copy", ctl: "D", n: "Other spell", label: "Other spell copy",
  targets: ["B1"], trace: { copied: true },
};

function sendStack(socket: WebSocketRoute, revision: number, returned = false, resolved = false) {
  const stack = resolved ? [other] : [returned ? {
    ...chosen, targets: ["C1"], trace: { origin: "battlefield", paid: chosen.trace.paid },
  } : chosen, other];
  const state = {
    game: { id: gameId },
    players: {
      A: { in: 1, life: 40, bf: [] },
      B: { in: 1, life: 39, bf: [{ id: returned ? "B2" : "B1", n: "Public engine", ctl: "B" }] },
      C: { in: 1, life: 40, bf: [{ id: "C1", n: "Retargeted creature", ctl: "C" }] },
      D: { in: 1, life: 40, bf: [{ id: "D1", n: "Chosen target", ctl: "D" }] },
    },
    turn: { active: "A", priority: "A", phase: "precombat_main", step: "main" },
    stack,
  };
  const canonicalState = JSON.stringify(state, (_key, value) =>
    value !== null && typeof value === "object" && !Array.isArray(value)
      ? Object.fromEntries(Object.keys(value).sort().map((key) => [key, value[key]]))
      : value);
  const view = createHash("sha256").update(canonicalState).digest("hex").slice(0, 20);
  socket.send(JSON.stringify({
    type: "projection", game: { ...lifecycle, state_revision: revision },
    packet: { v: "3.0", mode: "full", principal: "spectator", base: null, view, state,
      view_revision: revision, pkt: revision, decision: null },
  }));
}

test("@browser-lifecycle @T09 a spectator can trace one stack row and clear its exact source highlight", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.addInitScript((id) => sessionStorage.setItem("commander-room", id), roomId);
  await page.route("**/api/v1/**", (route) => {
    const path = new URL(route.request().url()).pathname;
    if (path === "/api/v1/system") return route.fulfill({ json: { card_data: { ready: true } } });
    if (path === "/api/v1/me") return route.fulfill({
      json: { guest: { guest_id: guestId, display_name: "Fixture observer", expires_at: "2099-01-01" } },
    });
    if (path === "/api/v1/me/table-preferences") return route.fulfill({ json: { guest_id: guestId, preferences: {}, colors: null } });
    if (path === "/api/v1/me/decks") return route.fulfill({ json: { decks: [] } });
    if (path === "/api/v1/rooms/" + roomId) {
      const room: Room = {
        room_id: roomId, owner_guest_id: "7".repeat(32), status: "started", game_id: gameId,
        format_profile: "commander_multiplayer", seat_count: 4, spectator: true,
        seats: ["A", "B", "C", "D"].map((seat) => ({
          seat, guest_id: null, mine: false, ready: true, deck: null, display_name: "Player " + seat,
        })),
      };
      return route.fulfill({ json: { room } });
    }
    if (path === gamePath) return route.fulfill({ json: { game: lifecycle } });
    return route.fulfill({ status: 404, json: { detail: "Fixture route unavailable." } });
  });
  let stream: WebSocketRoute | undefined;
  await page.routeWebSocket("**" + gamePath + "/stream", (socket) => {
    stream = socket;
    sendStack(socket, 1);
  });
  await page.goto("/");

  const trace = page.getByTestId("stack-trace");
  const chosenRow = page.locator('[data-stack-ref="S3"]');
  const otherRow = page.locator('[data-stack-ref="S2"]');
  const toggle = chosenRow.getByRole("button", { name: /^Trace / });
  const arrows = page.getByTestId("target-arrow-layer");
  await expect(trace).toHaveCount(0);
  await expect(toggle).toBeVisible();
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-pressed", "true");
  await expect(trace).toContainText("Public engine");
  await expect(trace).toContainText("Chosen target");
  await expect(trace).toContainText("2 blue mana · 1 life");
  await expect(arrows).toHaveAttribute("data-traced-source", "B1");

  await trace.hover();
  await expect(arrows).toHaveAttribute("data-traced-source", "B1");
  await toggle.click();
  await expect(trace).toHaveCount(0);
  await expect(arrows).not.toHaveAttribute("data-traced-source", "B1");

  await toggle.click();
  sendStack(stream!, 2, true);
  await expect(trace).toContainText("Public source unavailable");
  await expect(trace).toContainText("Retargeted creature");
  await expect(arrows).not.toHaveAttribute("data-traced-source", "B2");
  await trace.getByRole("button", { name: "Clear trace" }).click();
  await expect(trace).toHaveCount(0);

  await toggle.click();
  sendStack(stream!, 3, true, true);
  await expect(chosenRow).toHaveCount(0);
  await expect(trace).toHaveCount(0);
  await otherRow.getByRole("button", { name: /^Trace / }).click();
  await expect(trace).toContainText("Copy placed without payment");
});
