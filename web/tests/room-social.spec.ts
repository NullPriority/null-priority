import { createHash } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";
import type { GameLifecycle, PlayerInvitation, Room } from "../src/api";

const guestId = "1".repeat(32);
const ownerId = "2".repeat(32);
const openId = "a".repeat(32);
const closingId = "b".repeat(32);
const gameRoomId = "c".repeat(32);
const gameId = "d".repeat(32);

function room(id: string, playing = false, count: 2 | 4 = 2): Room {
  return { room_id: id, owner_guest_id: ownerId, status: playing ? "started" : "open", game_id: playing ? gameId : null,
    format_profile: count === 2 ? "commander_duel" : "commander_multiplayer", seat_count: count, spectator: playing, visibility: "public",
    seats: ["A", "B", "C", "D"].slice(0, count).map((seat) => ({
      seat, guest_id: seat === "A" ? ownerId : seat === "B" && !playing ? guestId : null, display_name: seat === "A" ? "Host" : seat === "B" ? "Fixture guest" : null,
      mine: seat === "B" && !playing, ready: false, deck: null,
    })),
  };
}

async function browserIdentity(page: Page) {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.addInitScript(() => { document.cookie = "commander_csrf=fixture-csrf; Path=/"; });
}

const guest = { guest_id: guestId, display_name: "Fixture guest", expires_at: "2099-01-01" };
const system = { card_data: { ready: true } };
const sessionPreferences = { guest_id: guestId, preferences: {}, colors: null };

test("public join and directed invites use the checked room routes", async ({ page }) => {
  const writes: unknown[] = [];
  let closing = false;
  const online = { id: "f".repeat(32), display_name: "Mora" };
  await browserIdentity(page);
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (request.method() === "POST") {
      expect(await request.headerValue("x-csrf-token")).toBe("fixture-csrf");
    }
    switch (path) {
      case "/api/v1/system": return route.fulfill({ json: system });
      case "/api/v1/me": return route.fulfill({ json: { guest } });
      case "/api/v1/me/table-preferences": return route.fulfill({ json: sessionPreferences });
      case "/api/v1/me/decks": return route.fulfill({ json: { decks: [] } });
      case "/api/v1/auth/providers": return route.fulfill({ json: { discord: false } });
      case "/api/v1/me/presence": return route.fulfill({ json: { invites: [] } });
      case "/api/v1/public/games": return route.fulfill({ json: { games: [] } });
      case "/api/v1/public/rooms": {
        const status = { format_profile: "commander_multiplayer", seat_count: 4, occupied: 1, status: "open" };
        return route.fulfill({ json: { rooms: [
          { ...status, room_id: openId, host_name: "Public host" },
          ...(!closing ? [{ ...status, room_id: closingId, host_name: "Closing host" }] : []),
          { ...status, room_id: gameRoomId, host_name: "Running host", status: "started" },
        ] } });
      }
      case "/api/v1/public/rooms/" + closingId + "/join":
        closing = true;
        return route.fulfill({ status: 409, json: { detail: "Room already started." } });
      case "/api/v1/public/rooms/" + openId + "/join":
        writes.push(request.postDataJSON());
        return route.fulfill({ json: { room: room(openId, false, 4) } });
      case "/api/v1/rooms/" + openId: return route.fulfill({ json: { room: room(openId, false, 4) } });
      case "/api/v1/rooms/" + openId + "/online-players": return route.fulfill({ json: { players: [online] } });
      case "/api/v1/rooms/" + openId + "/player-invites":
        writes.push(request.postDataJSON());
        return route.fulfill({ json: { invited: true } });
      default: return route.fulfill({ status: 404, json: { detail: "Fixture route unavailable." } });
    }
  });

  await page.goto("/#/public");
  const listings = page.getByRole("region", { name: "Open public tables" });
  await expect(listings.getByText("1 of 4 seats occupied", { exact: false })).toHaveCount(2);
  await expect(listings.getByText("Running host", { exact: false })).toHaveCount(0);
  await listings.getByRole("button", { name: "Join table hosted by Closing host" }).click();
  await expect(listings.getByRole("alert")).toHaveText("That table is no longer open. Choose another table.");
  await expect(listings.getByRole("button", { name: "Join table hosted by Closing host" })).toHaveCount(0);
  await listings.getByRole("button", { name: "Join table hosted by Public host" }).click();
  await expect(page.getByRole("heading", { name: "Commander table", exact: true })).toBeVisible();
  await expect(page.getByTestId("seat-B")).toHaveClass(/mine/);
  await page.getByText("Invite an online player", { exact: true }).click();
  await page.getByRole("combobox", { name: "Available player" }).selectOption({ label: "Mora" });
  await page.getByRole("combobox", { name: "Invitation type" }).selectOption({ label: "Invite to watch" });
  await page.getByRole("button", { name: "Send invitation" }).click();
  await expect(page.getByText("Invitation sent to Mora.")).toBeVisible();
  expect(writes).toEqual([{}, { player_id: online.id, kind: "watch" }]);
});

test("one visible heartbeat drives the inbox and clickable watcher invitation", async ({ page }, info) => {
  const seatInvite: PlayerInvitation = {
    id: "7".repeat(32), host_name: "Seat host", format_profile: "commander_duel", kind: "seat", expires_at: "2099-01-01T00:00:00Z",
  };
  const watchInvite: PlayerInvitation = {
    ...seatInvite, id: "8".repeat(32), host_name: "Watch host", kind: "watch",
  };
  const dismissInvite: PlayerInvitation = {
    ...seatInvite, id: "9".repeat(32), host_name: "Dismiss host",
  };
  const expired: PlayerInvitation = { ...seatInvite, id: "6".repeat(32), host_name: "Expired host", expires_at: "2000-01-01T00:00:00Z" };
  const posted: boolean[] = [];
  const resolved: string[] = [];
  let conflict = false;
  let dismissed = false;
  let watchAccepted = false;
  const game: GameLifecycle = {
    game_id: gameId, room_id: gameRoomId, format_profile: "commander_duel", status: "active", state_revision: 1,
    seat: null, spectator: true, role: "spectator", owner: false, can_stop: false, can_resume: false,
    created_at: "2026-11-28T14:00:00Z", updated_at: "2026-11-28T14:00:00Z", turn_sequence: 1, active_player: "A",
    phase: "precombat_main", step: "main", pending_principals: ["pilot:A"], winner: null, game_over: false,
    draw: false, pause_reason: null, commands: 0, decisions: 0, events: 0,
    persistence: { pending: false, pending_seconds: null, last_total_seconds: null, last_authoritative_seconds: null,
      last_derived_review_seconds: null },
  };
  await browserIdentity(page);
  await page.clock.install({ time: new Date("2026-11-28T15:00:00Z") });
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    switch (path) {
      case "/api/v1/system": return route.fulfill({ json: system });
      case "/api/v1/me": return route.fulfill({ json: { guest } });
      case "/api/v1/me/table-preferences": return route.fulfill({ json: sessionPreferences });
      case "/api/v1/me/decks": return route.fulfill({ json: { decks: [] } });
      case "/api/v1/me/games": return route.fulfill({ json: { games: [] } });
      case "/api/v1/auth/providers": return route.fulfill({ json: { discord: false } });
      case "/api/v1/me/presence": {
        expect(await request.headerValue("x-csrf-token")).toBe("fixture-csrf");
        const { available } = request.postDataJSON();
        posted.push(available);
        const invites = available && !watchAccepted ? [
          ...(dismissed && conflict ? [watchInvite] : []), seatInvite, ...(dismissed ? [] : [dismissInvite]), expired,
        ] : [];
        return route.fulfill({ json: { invites } });
      }
      case "/api/v1/me/invites/" + dismissInvite.id:
        expect(request.method()).toBe("DELETE");
        dismissed = true;
        resolved.push("dismiss");
        return route.fulfill({ json: { dismissed: true } });
      case "/api/v1/me/invites/" + seatInvite.id + "/accept":
        expect(request.method()).toBe("POST");
        conflict = true;
        resolved.push("stale");
        return route.fulfill({ status: 409, json: { detail: "The seat has filled." } });
      case "/api/v1/me/invites/" + watchInvite.id + "/accept":
        expect(request.method()).toBe("POST");
        expect(await request.headerValue("x-csrf-token")).toBe("fixture-csrf");
        watchAccepted = true;
        resolved.push("watch");
        return route.fulfill({ json: { room: room(gameRoomId, true) } });
      case "/api/v1/games/" + gameId:
        expect(watchAccepted).toBe(true);
        return route.fulfill({ json: { game } });
      default: return route.fulfill({ status: 404, json: { detail: "Fixture route unavailable." } });
    }
  });
  await page.routeWebSocket("**/api/v1/games/" + gameId + "/stream", (socket) => {
    expect(watchAccepted).toBe(true);
    const state = { game: { id: gameId }, players: { A: { in: 1, life: 40 }, B: { in: 1, life: 40 } },
      turn: { active: "A", phase: "precombat_main", priority: "A", step: "main" } };
    socket.send(JSON.stringify({ type: "projection", game,
      packet: { v: "3.0", mode: "full", principal: "spectator", base: null, view_revision: 1, pkt: 1, decision: null, state,
        view: createHash("sha256").update(JSON.stringify(state)).digest("hex").slice(0, 20) },
    }));
  });

  await page.goto("/");
  const inbox = page.getByRole("region", { name: "Table invitations" });
  const toast = page.getByRole("complementary", { name: "Table invitation notification" });
  await expect.poll(() => posted).toEqual([false]);
  await inbox.getByRole("checkbox", { name: "Available for invitations" }).check();
  await expect(toast.getByText("Seat host", { exact: false })).toBeVisible();
  await expect(inbox.getByText("Expired host")).toHaveCount(0);
  await expect(inbox.getByText("Dismiss host")).toBeVisible();
  await page.evaluate(() => {
    Object.defineProperty(document, "visibilityState", { configurable: true, value: "hidden" });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  const beforeHidden = posted.length;
  await page.clock.runFor(31_000);
  expect(posted).toHaveLength(beforeHidden);
  await page.evaluate(() => {
    Object.defineProperty(document, "visibilityState", { configurable: true, value: "visible" });
    document.dispatchEvent(new Event("visibilitychange"));
  });
  await expect.poll(() => posted.length).toBe(beforeHidden + 1);
  await inbox.getByRole("listitem").filter({ hasText: "Dismiss host" }).getByRole("button", { name: "Dismiss" }).click();
  await expect(inbox.getByText("Dismiss host")).toHaveCount(0);
  await toast.getByRole("button", { name: "Join table" }).click();
  await expect(toast.getByRole("alert")).toHaveText("That invitation can’t be used. The seat may have been taken.");
  await expect(inbox.getByText("Seat host")).toHaveCount(0);
  await toast.getByRole("button", { name: "Close" }).click();
  await expect(toast.getByText("Watch host", { exact: false })).toBeVisible();
  await toast.screenshot({ path: info.outputPath("watch-invite-desktop.png") });
  await toast.getByRole("button", { name: "Watch table" }).click();
  await expect(page.locator(".game-shell")).toHaveClass(/spectator-table/);
  await expect(page.getByTestId("player-A").locator('[aria-label="40 life"]')).toBeVisible();
  expect(resolved).toEqual(["dismiss", "stale", "watch"]);
});
