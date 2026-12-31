import { createHash } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";
import type { GameLifecycle, PlayerInvitation, PodReadiness, Room } from "../src/api.ts";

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

test("a lobby guest can queue a bug report without match context", async ({ page }) => {
  await browserIdentity(page);
  const reports: unknown[] = [];
  await page.route("**/api/v1/**", (route) => {
    switch (new URL(route.request().url()).pathname) {
      case "/api/v1/system": return route.fulfill({ json: system });
      case "/api/v1/me": return route.fulfill({ json: { guest } });
      case "/api/v1/me/table-preferences": return route.fulfill({ json: sessionPreferences });
      case "/api/v1/me/permissions":
        return route.fulfill({ json: { permissions: ["account.read"], has_match_roles: false } });
      case "/api/v1/bug-reports": {
        const report = route.request().postDataJSON();
        reports.push(report);
        return route.fulfill({ status: 202, json: { report_id: report.report_id, status: "queued" } });
      }
      default: return route.fulfill({ status: 404, json: {} });
    }
  });
  await page.goto("/");
  await page.getByRole("button", { name: "Report a bug", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "Report a bug", exact: true });
  await dialog.getByLabel("Title").fill("Saved decks did not open");
  await dialog.getByLabel("What happened").fill("The lobby kept showing the loading message.");
  await dialog.getByRole("button", { name: "Queue report", exact: true }).click();
  await expect(dialog.getByRole("status")).toHaveText("Report queued for publication.");
  expect(reports).toEqual([expect.objectContaining({ title: "Saved decks did not open" })]);
  expect(reports[0]).not.toHaveProperty("game_id");
});

test("pod readiness is explicit, clears in the seat picker, and keeps invitations separate", async ({ page, browser }) => {
  const receiver = await browser.newPage();
  const receiverId = "3".repeat(32);
  const playerId = "4".repeat(32);
  const choice: PodReadiness = { format_profile: "commander_multiplayer", expected_minutes: 75 };
  const updates: (PodReadiness | null)[] = [];
  const invitations: unknown[] = [];
  let ready: PodReadiness | null = null;
  let pickerUnavailable = false;
  const invite: PlayerInvitation = {
    id: "5".repeat(32), host_name: "Fixture guest", format_profile: "commander_multiplayer",
    kind: "seat", expires_at: "2099-01-01T00:00:00Z",
  };
  try {
    await browserIdentity(page);
    await browserIdentity(receiver);
    await page.addInitScript((id) => sessionStorage.setItem("commander-room", id), openId);
    await page.route("**/api/v1/**", async (route) => {
      const request = route.request();
      const url = new URL(request.url());
      switch (url.pathname) {
        case "/api/v1/system": return route.fulfill({ json: system });
        case "/api/v1/me": return route.fulfill({ json: { guest } });
        case "/api/v1/me/decks": return route.fulfill({ json: { decks: [] } });
        case "/api/v1/me/table-preferences": return route.fulfill({ json: sessionPreferences });
        case "/api/v1/me/presence": return route.fulfill({ json: { available: true, invites: [] } });
        case "/api/v1/rooms/" + openId: return route.fulfill({ json: { room: room(openId, false, 4) } });
        case "/api/v1/rooms/" + openId + "/online-players": {
          const kind = url.searchParams.get("kind");
          expect(["seat", "watch"]).toContain(kind);
          if (pickerUnavailable) return route.fulfill({ status: 503, json: { detail: "Try again." } });
          return route.fulfill({ json: {
            players: [{ id: playerId, display_name: "Ready guest", ...(kind === "seat" && ready ? { pod_ready: ready } : {}) }],
          } });
        }
        case "/api/v1/rooms/" + openId + "/player-invites":
          invitations.push(request.postDataJSON());
          return route.fulfill({ json: { invited: true } });
        default: return route.fulfill({ status: 404, json: { detail: "Fixture route unavailable." } });
      }
    });
    await receiver.route("**/api/v1/**", async (route) => {
      const request = route.request();
      switch (new URL(request.url()).pathname) {
        case "/api/v1/system": return route.fulfill({ json: system });
        case "/api/v1/me": return route.fulfill({ json: { guest: { ...guest, guest_id: receiverId, display_name: "Ready guest" } } });
        case "/api/v1/me/table-preferences": return route.fulfill({ json: { ...sessionPreferences, guest_id: receiverId } });
        case "/api/v1/me/decks": return route.fulfill({ json: { decks: [] } });
        case "/api/v1/public/rooms": return route.fulfill({ json: { rooms: [] } });
        case "/api/v1/public/games": return route.fulfill({ json: { games: [] } });
        case "/api/v1/auth/providers": return route.fulfill({ json: { discord: false } });
        case "/api/v1/me/presence": {
          expect(await request.headerValue("x-csrf-token")).toBe("fixture-csrf");
          const body = request.postDataJSON();
          if (Object.hasOwn(body, "pod_ready")) {
            ready = body.pod_ready;
            updates.push(ready);
          }
          return route.fulfill({ json: { available: true, invites: invitations.length ? [invite] : [],
            ...(ready ? { pod_ready: ready } : {}) } });
        }
        default: return route.fulfill({ status: 404, json: { detail: "Fixture route unavailable." } });
      }
    });
    await receiver.goto("/");
    const form = receiver.getByRole("group", { name: "Ready for a pod" });
    await expect(form.getByRole("button", { name: "Mark ready" })).toBeVisible();
    expect(updates).toEqual([]);
    await form.getByLabel("Preferred format").selectOption("commander_multiplayer");
    await form.getByLabel("Expected session length in minutes").fill("75");
    await form.getByRole("button", { name: "Mark ready" }).click();
    await expect(form.getByRole("button", { name: "Clear readiness" })).toBeVisible();
    expect(updates).toEqual([choice]);
    expect(invitations).toEqual([]);
    await expect(receiver.getByRole("complementary", { name: "Table invitation notification" })).toHaveCount(0);

    await page.goto("/");
    await page.getByText("Invite an online player", { exact: true }).click();
    const picker = page.getByRole("list", { name: "Available players" });
    const readyLabel = "Available in app · Ready · Commander table · 75 min";
    await expect(picker.getByText(readyLabel, { exact: true })).toHaveCount(1);
    pickerUnavailable = true;
    await page.getByRole("button", { name: "Refresh available players" }).click();
    await expect(page.getByText("Couldn’t refresh available players.")).toBeVisible();
    await expect(picker).toHaveCount(0);
    await expect(picker.getByText(readyLabel, { exact: true })).toHaveCount(0);
    pickerUnavailable = false;
    await page.getByRole("button", { name: "Refresh available players" }).click();
    await expect(picker.getByText(readyLabel, { exact: true })).toHaveCount(1);
    await page.getByRole("combobox", { name: "Invitation type" }).selectOption("watch");
    await expect(picker.getByText("Ready guest", { exact: true })).toHaveCount(1);
    await expect(picker.getByText(readyLabel, { exact: true })).toHaveCount(0);
    await page.getByRole("combobox", { name: "Invitation type" }).selectOption("seat");
    await picker.getByRole("button", { name: "Invite Ready guest", exact: true }).click();
    await expect(page.getByText("Invitation sent to Ready guest.")).toBeVisible();
    expect(invitations).toEqual([{ player_id: playerId, kind: "seat" }]);
    await expect(receiver.getByRole("complementary", { name: "Table invitation notification" })
      .getByRole("button", { name: "Accept" })).toBeVisible();

    await form.getByRole("button", { name: "Clear readiness" }).click();
    await expect(form.getByRole("button", { name: "Mark ready" })).toBeVisible();
    expect(updates).toEqual([choice, null]);
    await page.getByRole("button", { name: "Refresh available players" }).click();
    await expect(picker.getByText("Ready guest", { exact: true })).toHaveCount(1);
    expect(invitations).toHaveLength(1);
  } finally {
    await receiver.close();
  }
});

test("public join and directed invites use the checked room routes", async ({ page }) => {
  const writes: unknown[] = [];
  let closing = false;
  let requested = false;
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
      case "/api/v1/me/presence": return route.fulfill({ json: { available: true, invites: [] } });
      case "/api/v1/public/games": return route.fulfill({ json: { games: [] } });
      case "/api/v1/public/rooms": {
        const status = { format_profile: "commander_multiplayer", seat_count: 4, occupied: 1, status: "open", visibility: "public" };
        return route.fulfill({ json: { rooms: [
          { ...status, room_id: openId, host_name: "Public host" },
          ...(!closing ? [{ ...status, room_id: closingId, host_name: "Closing host" }] : []),
          { ...status, room_id: "e".repeat(32), host_name: "", visibility: "invite", occupied: 2 },
          { ...status, room_id: "f".repeat(32), host_name: "Full host", occupied: 4 },
          { ...status, room_id: gameRoomId, host_name: "Running host", status: "started" },
        ] } });
      }
      case "/api/v1/public/rooms/" + closingId + "/join":
        closing = true;
        return route.fulfill({ status: 409, json: { detail: "Room already started." } });
      case "/api/v1/public/rooms/" + openId + "/join":
        writes.push(request.postDataJSON());
        if (!requested) {
          requested = true;
          return route.fulfill({ status: 409, json: { detail: {
            code: "room_join_approval_requested", message: "Join request sent. Try joining again after the host approves it.",
          } } });
        }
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
  const listings = page.getByRole("region", { name: "Open tables" });
  await expect(page.getByRole("link", { name: "Games", exact: true })).toHaveAttribute("aria-current", "page");
  await expect(listings.getByText("1 of 4 seats occupied", { exact: false })).toHaveCount(2);
  await expect(listings.getByText("Running host", { exact: false })).toHaveCount(0);
  const privateTable = listings.getByRole("listitem").filter({ hasText: "Invite only" });
  const fullTable = listings.getByRole("listitem").filter({ hasText: "Full host" });
  await expect(privateTable).toContainText("2 of 4 seats occupied");
  await expect(fullTable).toContainText("4 of 4 seats occupied");
  await expect(privateTable.getByRole("button")).toHaveCount(0);
  await expect(fullTable.getByRole("button")).toHaveCount(0);
  await listings.getByRole("button", { name: "Join table hosted by Closing host" }).click();
  await expect(listings.getByRole("alert")).toHaveText("That table is no longer open. Choose another table.");
  await expect(listings.getByRole("button", { name: "Join table hosted by Closing host" })).toHaveCount(0);
  await listings.getByRole("button", { name: "Join table hosted by Public host" }).click();
  await expect(listings.getByRole("status")).toContainText("Join request sent.");
  await listings.getByRole("button", { name: "Join table hosted by Public host" }).click();
  await expect(page.getByRole("heading", { name: "Commander table", exact: true })).toBeVisible();
  await expect(page.getByTestId("seat-B")).toHaveClass(/mine/);
  await page.getByText("Invite an online player", { exact: true }).click();
  await page.getByRole("combobox", { name: "Invitation type" }).selectOption({ label: "Invite to watch" });
  await page.getByRole("button", { name: "Invite Mora", exact: true }).click();
  await expect(page.getByText("Invitation sent to Mora.")).toBeVisible();
  expect(writes).toEqual([{}, {}, { player_id: online.id, kind: "watch" }]);
});

test("the room host can review join requests and sends the current seat removal token", async ({ page }) => {
  const idOnce = "5".repeat(32);
  const idBan = "6".repeat(32);
  const removalToken = "7".repeat(32);
  const writes: unknown[] = [];
  const hosted = room(openId);
  hosted.visibility = "invite";
  hosted.seats[0] = { ...hosted.seats[0], mine: true };
  hosted.seats[1] = { ...hosted.seats[1], mine: false, removal_token: removalToken };
  hosted.join_requests = [{ id: idOnce, display_name: "Mora" }, { id: idBan, display_name: "Arden" }];
  await browserIdentity(page);
  await page.addInitScript((roomId) => sessionStorage.setItem("commander-room", roomId), openId);
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const roomPath = "/api/v1/rooms/" + openId;
    switch (url.pathname) {
      case "/api/v1/system": return route.fulfill({ json: system });
      case "/api/v1/me": return route.fulfill({ json: { guest: { ...guest, guest_id: ownerId } } });
      case "/api/v1/me/table-preferences": return route.fulfill({ json: { ...sessionPreferences, guest_id: ownerId } });
      case "/api/v1/me/decks": return route.fulfill({ json: { decks: [] } });
      case "/api/v1/auth/providers": return route.fulfill({ json: { discord: false } });
      case "/api/v1/me/presence": return route.fulfill({ json: { available: true, invites: [] } });
      case roomPath: return route.fulfill({ json: { room: hosted } });
      case roomPath + "/online-players":
        return route.fulfill({ json: { players: [{ id: "8".repeat(32), display_name: "Available guest" }] } });
      case roomPath + "/join-requests/" + idOnce:
      case roomPath + "/join-requests/" + idBan: {
        expect(request.method()).toBe("PUT");
        expect(await request.headerValue("x-csrf-token")).toBe("fixture-csrf");
        writes.push(request.postDataJSON());
        hosted.join_requests = hosted.join_requests?.filter((invite) => !url.pathname.endsWith(invite.id));
        return route.fulfill({ json: { room: hosted } });
      }
      case roomPath + "/seats/B":
        expect(request.method()).toBe("DELETE");
        writes.push(url.searchParams.get("expected_token"));
        hosted.seats[1] = { ...hosted.seats[1], guest_id: null, display_name: null };
        return route.fulfill({ json: { room: hosted } });
      default: return route.fulfill({ status: 404, json: { detail: "Fixture route unavailable." } });
    }
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Commander duel" })).toBeVisible();
  await expect(page.getByText("Invite a watcher", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Let Mora join once more" }).click();
  await expect(page.getByText("The player can join this room once more.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Let Mora join once more" })).toHaveCount(0);
  await page.getByRole("button", { name: "Ban Arden from this room" }).click();
  await expect(page.getByText("The player is banned from this room.")).toBeVisible();
  await expect(page.getByRole("heading", { name: "Join requests" })).toHaveCount(0);
  await page.getByTestId("remove-seat-B").click();
  await expect(page.getByTestId("seat-B")).toContainText("Open seat");
  await page.getByText("Invite an online player", { exact: true }).click();
  await expect(page.getByRole("list", { name: "Available players" })).toBeVisible();
  await expect(page.getByRole("combobox", { name: "Invitation type" })).toHaveCount(0);
  expect(writes).toEqual([{ decision: "permit_once" }, { decision: "ban" }, removalToken]);
  hosted.status = "closed";
  await expect(page.getByRole("heading", { name: "Find your table" })).toBeVisible();
});

test("visible invitation polling respects privacy, retries, and the current view", async ({ page }, info) => {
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
  const playingInvite: PlayerInvitation = { ...seatInvite, id: "a".repeat(32), host_name: "Another table" };
  const posted: { available: boolean; allow_private_profile: boolean }[] = [];
  const resolved: string[] = [];
  let conflict = false;
  let dismissed = false;
  let watchAccepted = false;
  let watchAttempts = 0;
  let privateProfile = true;
  let gameInviteSent = false;
  let gameInviteDeclined = false;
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
        const preference = request.postDataJSON();
        posted.push(preference);
        const available = preference.available && (!privateProfile || preference.allow_private_profile);
        const invites = watchAccepted
          ? (gameInviteSent && !gameInviteDeclined ? [playingInvite] : [])
          : [ ...(dismissed && conflict ? [watchInvite] : []), seatInvite, ...(dismissed ? [] : [dismissInvite]), expired ];
        return route.fulfill({ json: { available, invites } });
      }
      case "/api/v1/me/invites/" + dismissInvite.id:
        expect(request.method()).toBe("DELETE");
        dismissed = true;
        resolved.push("dismiss");
        return route.fulfill({ json: { dismissed: true } });
      case "/api/v1/me/invites/" + playingInvite.id:
        expect(request.method()).toBe("DELETE");
        gameInviteDeclined = true;
        resolved.push("in-game decline");
        return route.fulfill({ json: { dismissed: true } });
      case "/api/v1/me/invites/" + seatInvite.id + "/accept":
        expect(request.method()).toBe("POST");
        conflict = true;
        resolved.push("stale");
        return route.fulfill({ status: 409, json: { detail: "The seat has filled." } });
      case "/api/v1/me/invites/" + watchInvite.id + "/accept":
        expect(request.method()).toBe("POST");
        expect(await request.headerValue("x-csrf-token")).toBe("fixture-csrf");
        watchAttempts++;
        if (watchAttempts === 1) return route.fulfill({ status: 503, json: { detail: "Try again." } });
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
  const availability = inbox.getByRole("checkbox", { name: "Available for invitations in the app" });
  await expect.poll(() => posted[0]).toEqual({ available: true, allow_private_profile: false });
  await expect(availability).not.toBeChecked();
  await availability.check();
  await expect.poll(() => posted.at(-1)).toEqual({ available: true, allow_private_profile: true });
  await availability.uncheck();
  await expect.poll(() => posted.at(-1)).toEqual({ available: false, allow_private_profile: false });
  privateProfile = false;
  await page.reload();
  await expect(availability).not.toBeChecked();
  await expect.poll(() => posted.at(-1)).toEqual({ available: false, allow_private_profile: false });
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
  await inbox.getByRole("listitem").filter({ hasText: "Dismiss host" }).getByRole("button", { name: "Decline" }).click();
  await expect(inbox.getByText("Dismiss host")).toHaveCount(0);
  await toast.getByRole("button", { name: "Accept" }).click();
  await expect(toast.getByRole("alert")).toHaveText("That invitation can’t be used. The seat may have been taken.");
  await expect(inbox.getByText("Seat host")).toHaveCount(0);
  await toast.getByRole("button", { name: "Close" }).click();
  await expect(toast.getByText("Watch host", { exact: false })).toBeVisible();
  await toast.screenshot({ path: info.outputPath("watch-invite-desktop.png") });
  await toast.getByRole("button", { name: "Accept" }).click();
  await expect(toast.getByRole("alert")).toHaveText("Couldn’t update that invitation. Try again.");
  await expect(page.getByRole("heading", { name: "Find your table" })).toBeVisible();
  await toast.getByRole("button", { name: "Accept" }).click();
  await expect(page.locator(".game-shell")).toHaveClass(/spectator-table/);
  await expect(page.getByTestId("player-A").locator('[aria-label="40 life"]')).toBeVisible();

  gameInviteSent = true;
  await page.clock.runFor(5_100);
  await expect(toast.getByText("Another table", { exact: false })).toBeVisible();
  await expect(page.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
  await toast.getByRole("button", { name: "Decline" }).click();
  await expect(toast).toHaveCount(0);
  await expect(page.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
  expect(resolved).toEqual(["dismiss", "stale", "watch", "in-game decline"]);
});


test("online guests can decline or accept a real host invitation", async ({ page, browser, baseURL }, info) => {
  await page.goto("/");
  await page.getByTestId("display-name").fill("Social test host");
  await page.getByTestId("create-guest").click();
  await page.getByTestId("create-room").click();
  const initialLookup = page.waitForResponse((response) =>
    response.request().method() === "GET" && new URL(response.url()).pathname.endsWith("/online-players"),
  );
  await page.getByText("Invite an online player", { exact: true }).click();
  const picker = page.locator(".room-player-invites");
  const initial = await initialLookup;
  expect(initial.ok()).toBe(true);
  const { players } = await initial.json() as { players: { display_name: string }[] };
  expect(players.map((player) => player.display_name)).not.toContain("Social online guest");

  const guestContext = await browser.newContext({ baseURL, viewport: { width: 390, height: 844 } });
  try {
    const receiver = await guestContext.newPage();
    await receiver.goto("/");
    await receiver.getByTestId("display-name").fill("Social online guest");
    await receiver.getByTestId("create-guest").click();
    const inbox = receiver.getByRole("region", { name: "Table invitations" });
    await expect(inbox.getByRole("checkbox", { name: "Available for invitations in the app" })).toBeChecked();
    const player = picker.getByRole("list", { name: "Available players" });
    await expect(player.getByText("Social online guest", { exact: true })).toHaveCount(1);
    const send = player.getByRole("button", { name: "Invite Social online guest", exact: true });
    await send.click();
    await expect(picker.getByRole("status")).toHaveText("Invitation sent to Social online guest.");

    const prompt = receiver.getByRole("complementary", { name: "Table invitation notification" });
    await expect(prompt.getByRole("status")).toContainText("You’re invited to join a table hosted by Social test host.");
    await expect(receiver.getByRole("heading", { name: "Find your table" })).toBeVisible();
    await prompt.screenshot({ path: info.outputPath("online-invite-phone.png") });
    await prompt.getByRole("button", { name: "Decline" }).click();
    await expect(prompt).toHaveCount(0);
    await expect(receiver.getByRole("heading", { name: "Find your table" })).toBeVisible();

    await receiver.getByTestId("create-room").click();
    await expect(receiver.getByTestId("seat-A")).toHaveClass(/mine/);
    const existingRoomId = await receiver.evaluate(() => sessionStorage.getItem("commander-room"));
    expect(existingRoomId).toBeTruthy();
    await send.click();
    await expect(prompt.getByRole("status")).toContainText("You’re invited to join a table hosted by Social test host.");
    await expect(receiver.getByTestId("seat-A")).toHaveClass(/mine/);
    await prompt.getByRole("button", { name: "Accept" }).click();
    await expect(receiver.getByTestId("seat-B")).toHaveClass(/mine/);
    await expect(page.getByTestId("seat-B")).toContainText("Social online guest");

    const previous = await receiver.evaluate(async (roomId) => {
      const tab = sessionStorage.getItem("commander-browser-tab")!;
      const response = await fetch("/api/v1/rooms/" + roomId, { headers: { "X-Commander-Tab": tab } });
      return (await response.json() as { room: Room }).room;
    }, existingRoomId!);
    expect(previous.seats.find((seat) => seat.mine)?.seat).toBe("A");
  } finally {
    await guestContext.close();
  }
});

test("Meridian keeps one availability switch and still delivers pending invitations", async ({ page }, info) => {
  await browserIdentity(page);
  await page.setViewportSize({ width: 1366, height: 768 });
  const presence: { available: boolean; allow_private_profile: boolean }[] = [];
  const invitation: PlayerInvitation = {
    id: "9".repeat(32), host_name: "Practice host", format_profile: "commander_multiplayer",
    kind: "seat", expires_at: "2099-01-01T00:00:00Z",
  };
  let sent = false;
  let dismissed = false;
  await page.route("**/api/v1/**", route => {
    const request = route.request();
    switch (new URL(request.url()).pathname) {
      case "/api/v1/system": return route.fulfill({ json: system });
      case "/api/v1/me": return route.fulfill({ json: { guest } });
      case "/api/v1/me/table-preferences": return route.fulfill({ json: sessionPreferences });
      case "/api/v1/me/games": return route.fulfill({ json: { games: [] } });
      case "/api/v1/auth/providers": return route.fulfill({ json: { discord: false } });
      case "/api/v1/me/presence": {
        const input = request.postDataJSON();
        presence.push(input);
        return route.fulfill({ json: { available: input.available,
          invites: input.available && sent && !dismissed ? [invitation] : [] } });
      }
      case "/api/v1/me/invites/" + invitation.id:
        expect(request.method()).toBe("DELETE");
        dismissed = true;
        return route.fulfill({ json: { dismissed: true } });
      default: return route.fulfill({ status: 404, json: {} });
    }
  });

  await page.goto("/tabletop");
  const availability = page.getByRole("switch", { name: "Available for invites" });
  await expect(availability).toHaveAttribute("title", /In-app availability only/);
  const toast = page.getByRole("complementary", { name: "Table invitation notification" });
  await expect(availability).toHaveAttribute("aria-checked", "true");
  await expect.poll(() => presence[0]).toEqual({ available: true, allow_private_profile: false });
  await expect(page.getByRole("region", { name: "Table invitations", exact: true })).toHaveCount(0);
  await expect(page.getByRole("group", { name: "Ready for a pod" })).toHaveCount(0);
  await expect(toast).toHaveCount(0);
  const evidence = process.env.MTG_TABLETOP_EVIDENCE_DIR;
  if (evidence) await page.screenshot({ path: evidence + "/invites-available.png", animations: "disabled" });

  await availability.press("Space");
  await expect(availability).toHaveAttribute("aria-checked", "false");
  await expect.poll(() => presence.at(-1)?.available).toBe(false);
  const previousRequests = presence.length;
  await page.reload();
  await expect(availability).toHaveAttribute("aria-checked", "false");
  await expect.poll(() => presence.length).toBeGreaterThan(previousRequests);
  expect(presence.at(-1)?.available).toBe(false);
  if (evidence) await page.screenshot({ path: evidence + "/invites-off.png", animations: "disabled" });

  sent = true;
  await availability.click();
  await expect(availability).toHaveAttribute("aria-checked", "true");
  await expect(toast).toContainText("Practice host");
  await toast.getByRole("button", { name: "Decline", exact: true }).click();
  await expect.poll(() => dismissed).toBe(true);
  await expect(toast).toHaveCount(0);
});


test("@browser-lifecycle @T21 Meridian lists joinable and watchable tables in the lobby and refreshes them", async ({ page }, info) => {
  await browserIdentity(page);
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.clock.install({ time: new Date("2026-11-28T15:00:00Z") });
  const actions: string[] = [];
  let published = false;
  let leftWatchable = true;
  const listing = { room_id: openId, format_profile: "commander_multiplayer", seat_count: 4, occupied: 4,
    joinable: true, status: "open", visibility: "public", host_name: "Open host" };
  const running = { game_id: gameId, status: "active", created_at: "2026-11-28T14:58:00Z", seat_count: 4,
    format_profile: "commander_multiplayer", host: "Playing host", visibility: "public", can_rejoin: false };
  await page.route("**/api/v1/**", route => {
    switch (new URL(route.request().url()).pathname) {
      case "/api/v1/system": return route.fulfill({ json: system });
      case "/api/v1/me": return route.fulfill({ json: { guest } });
      case "/api/v1/me/table-preferences": return route.fulfill({ json: sessionPreferences });
      case "/api/v1/me/games": return route.fulfill({ json: { games: [] } });
      case "/api/v1/me/decks": return route.fulfill({ json: { decks: [] } });
      case "/api/v1/me/presence": return route.fulfill({ json: { available: true, invites: [] } });
      case "/api/v1/public/rooms":
        return route.fulfill({ json: { rooms: published ? [listing,
          { ...listing, room_id: closingId, host_name: "Full host", joinable: false },
          { ...listing, room_id: gameRoomId, host_name: "Private host", visibility: "invite" },
        ] : [] } });
      case "/api/v1/public/games":
        return route.fulfill({ json: { games: published ? [
          ...(leftWatchable ? [running] : []),
          { ...running, game_id: "f".repeat(32), host: "Private game", visibility: "invite" },
        ] : [] } });
      case "/api/v1/public/games/" + gameId + "/watch":
        actions.push("watch");
        leftWatchable = false;
        return route.fulfill({ status: 409, json: { detail: "This game is no longer available." } });
      case "/api/v1/public/rooms/" + openId + "/join":
        actions.push("join");
        return route.fulfill({ json: { room: room(openId, false, 4) } });
      case "/api/v1/rooms/" + openId: return route.fulfill({ json: { room: room(openId, false, 4) } });
      default: return route.fulfill({ status: 404, json: {} });
    }
  });
  await page.goto("/tabletop");
  const tableLink = page.getByRole("link", { name: "Tables", exact: true });
  await expect(tableLink).toHaveAttribute("aria-current", "page");
  await expect(page.getByRole("link", { name: "Public tables", exact: true })).toHaveCount(0);
  const host = page.getByRole("region", { name: "Host a table", exact: true });
  const join = page.getByRole("region", { name: "Join by invite", exact: true });
  const directory = page.getByRole("region", { name: "Tables", exact: true });
  await expect(directory.getByText("No open tables.")).toBeVisible();

  const [hostRect, joinRect, tableRect] = await Promise.all([host.boundingBox(), join.boundingBox(), directory.boundingBox()]);
  expect(hostRect!.x + hostRect!.width).toBeLessThan(tableRect!.x);
  expect(Math.abs(joinRect!.x - hostRect!.x)).toBeLessThan(1);
  expect(hostRect!.y + hostRect!.height).toBeLessThan(joinRect!.y);
  expect(Math.abs(tableRect!.y - hostRect!.y)).toBeLessThan(1);
  expect(tableRect!.y + tableRect!.height + 1).toBeGreaterThanOrEqual(joinRect!.y + joinRect!.height);
  expect(tableRect!.width / hostRect!.width).toBeCloseTo(2, 1);

  published = true;
  await page.clock.runFor(8_300);
  const joinTable = directory.getByRole("button", { name: "Join table hosted by Open host" });
  const watch = directory.getByRole("button", { name: "Watch game" });
  await expect(joinTable).toBeVisible();
  await expect(watch).toBeVisible();
  await expect(directory).not.toContainText("Private game");
  await expect(directory).not.toContainText("Private host");
  await expect(directory).not.toContainText("Full host");
  const folder = process.env.MTG_TABLETOP_EVIDENCE_DIR;
  if (folder) await page.screenshot({ path: folder + "/" + info.project.name + "-meridian-tables.png", animations: "disabled" });
  await page.setViewportSize({ width: 390, height: 740 });
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth))
    .toBeLessThanOrEqual(1);
  const [narrowHost, narrowJoin] = await Promise.all([host.boundingBox(), join.boundingBox()]);
  expect(narrowHost!.y + narrowHost!.height).toBeLessThan(narrowJoin!.y);
  await page.reload();
  await expect(joinTable).toBeVisible();
  await expect(host.getByTestId("create-room")).toBeHidden();
  await expect(join.getByTestId("seat-select")).toBeHidden();
  const fold = await joinTable.boundingBox();
  expect(fold!.y + fold!.height).toBeLessThan(740);
  if (folder) await page.screenshot({ path: folder + "/meridian-tables-phone.png", animations: "disabled" });
  await join.getByTestId("invite-code").fill("a".repeat(32));
  await expect(join.getByTestId("seat-select")).toBeVisible();
  await host.locator("summary").click();
  await host.getByLabel("Table visibility").selectOption("invite");
  await expect(host.getByTestId("create-room")).toHaveText("Create invite-only table");
  await page.setViewportSize({ width: 1366, height: 768 });

  await watch.click();
  await expect.poll(() => actions.slice()).toEqual(["watch"]);
  await expect(watch).toHaveCount(0);
  await joinTable.click();
  await expect(page.getByTestId("seat-B")).toHaveClass(/mine/);
  expect(actions).toEqual(["watch", "join"]);
});
