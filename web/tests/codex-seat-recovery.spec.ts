import { createHash } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";
import type { GameLifecycle, Room } from "../src/api.ts";
import { openGameMenu } from "./support/startup.ts";

const roomId = "9".repeat(32);
const gameId = "8".repeat(32);
const hostId = "7".repeat(32);
const gamePath = "/api/v1/games/" + gameId;
const revision = 41;
const reason = "Codex seat B paused because Codex did not return a usable choice after 3 attempts.";

async function openSavedGame(page: Page, spectator: boolean) {
  let resumeRequests = 0;
  const guestId = (spectator ? "5" : "6").repeat(32);
  const principal = spectator ? "spectator" : "pilot:C";
  function lifecycle(): GameLifecycle {
    const paused = resumeRequests === 0;
    return {
      game_id: gameId, room_id: roomId, format_profile: "commander_multiplayer",
      status: paused ? "paused" : "active", state_revision: revision,
      seat: spectator ? null : "C", spectator, role: spectator ? "spectator" : "player", owner: false,
      can_stop: false, can_resume: paused && !spectator,
      created_at: "2026-11-28T12:00:00Z", updated_at: "2026-11-28T12:00:00Z",
      turn_sequence: 4, active_player: "B", phase: "precombat_main", step: "main",
      pending_principals: paused ? [] : ["pilot:B"], winner: null, game_over: false, draw: false,
      pause_reason: paused ? { kind: "codex_pilot", label: reason } : null,
      commands: 3, decisions: 3, events: 0,
      persistence: { pending: false, pending_seconds: null, last_total_seconds: null,
        last_authoritative_seconds: null, last_derived_review_seconds: null },
    };
  }

  await page.addInitScript(({ room }) => {
    sessionStorage.setItem("commander-room", room);
    document.cookie = "commander_csrf=fixture-csrf; Path=/";
  }, { room: roomId });
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const pathname = new URL(request.url()).pathname;
    if (pathname === "/api/v1/system") return route.fulfill({ json: { card_data: { ready: true } } });
    if (pathname === "/api/v1/me") return route.fulfill({
      json: { guest: { guest_id: guestId, display_name: "Fixture guest", expires_at: "2099-01-01" } },
    });
    if (pathname === "/api/v1/me/table-preferences") return route.fulfill({
      json: { guest_id: guestId, preferences: {}, colors: null },
    });
    if (pathname === "/api/v1/me/decks") return route.fulfill({ json: { decks: [] } });
    if (pathname === "/api/v1/rooms/" + roomId) {
      const room: Room = {
        room_id: roomId, owner_guest_id: hostId, status: "started", game_id: gameId,
        format_profile: "commander_multiplayer", seat_count: 4, spectator,
        seats: ["A", "B", "C", "D"].map((seat) => ({
          seat, guest_id: seat === "A" ? hostId : seat === "C" && !spectator ? guestId : null,
          mine: seat === "C" && !spectator, ready: true, deck: null, display_name: "Player " + seat,
        })),
      };
      return route.fulfill({ json: { room } });
    }
    if (pathname === gamePath) return route.fulfill({ json: { game: lifecycle() } });
    if (pathname === gamePath + "/resume") {
      expect(spectator).toBe(false);
      expect(request.method()).toBe("POST");
      expect(await request.headerValue("x-csrf-token")).toBe("fixture-csrf");
      expect(request.postDataJSON()).toEqual({});
      resumeRequests += 1;
      return route.fulfill({ json: { game: lifecycle() } });
    }
    return route.fulfill({ status: 404, json: { detail: "Fixture route unavailable." } });
  });
  await page.routeWebSocket("**" + gamePath + "/stream", (socket) => {
    const state = {
      game: { id: gameId },
      players: Object.fromEntries(["A", "B", "C", "D"].map((seat) => [seat, { in: 1, life: 40 }])),
      turn: { active: "B", phase: "precombat_main", priority: "B", step: "main" },
    };
    const view = createHash("sha256").update(JSON.stringify(state)).digest("hex").slice(0, 20);
    socket.send(JSON.stringify({
      type: "projection", game: lifecycle(),
      packet: { v: "3.0", mode: "full", principal, base: null, view, state, view_revision: revision, pkt: 1, decision: null },
    }));
  });
  await page.goto("/");
  await expect(page.getByTestId("paused-banner")).toContainText("Codex seat paused");
  await expect(page.getByTestId("paused-banner")).toContainText(reason);
  await openGameMenu(page);
  return () => resumeRequests;
}

test("@browser-lifecycle a saved Codex pause offers a seated player fresh chats and keeps spectators read-only", async ({ page, browser }) => {
  const spectator = await browser.newPage();
  try {
    const spectatorCalls = await openSavedGame(spectator, true);
    await expect(spectator.getByTestId("resume-game")).toHaveCount(0);
    const seatedCalls = await openSavedGame(page, false);
    const resume = page.getByTestId("resume-game");
    await expect(resume).toHaveText("Resume with fresh Codex chats");
    await resume.click();
    await expect(page.getByTestId("game-status")).toHaveText("In progress");
    await expect(page.getByText("Match resumed from the saved decision. Codex seats will use fresh chats.", { exact: true })).toBeVisible();
    await expect(page.locator(".game-shell")).toHaveAttribute("data-view-revision", String(revision));
    expect(seatedCalls()).toBe(1);
    expect(spectatorCalls()).toBe(0);
  } finally {
    await spectator.close();
  }
});
