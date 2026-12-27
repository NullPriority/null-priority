import { expect, test } from "@playwright/test";
import { account } from "./support/accountJourney";

test("fresh private notice tabs request only the linked recipient while the lobby stays open", async ({ page, context }) => {
  const invitation = "a".repeat(32);
  const friend = "f".repeat(32);
  const guest = { guest_id: "1".repeat(32), display_name: "Player", discord_linked: true, expires_at: "2099-01-01" };
  const actions: string[] = [];
  await context.addInitScript(() => { document.cookie = "commander_csrf=mock; Path=/"; });
  await context.route("**/api/v1/**", async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const ok = (json: object) => route.fulfill({ json });
    switch (path) {
      case "/api/v1/system": return ok({ card_data: { ready: true } });
      case "/api/v1/me": return ok({ guest });
      case "/api/v1/auth/providers": return ok({ discord: true });
      case "/api/v1/me/games": return ok({ games: [] });
      case "/api/v1/me/decks": return ok({ decks: [] });
      case "/api/v1/me/table-preferences": return ok({ guest_id: guest.guest_id, preferences: {}, colors: null });
      case "/api/v1/me/presence": {
        const body = request.postDataJSON();
        return ok({
          available: true,
          invites: body.target_invite_id === invitation ? [{ id: invitation, kind: "seat",
            format_profile: "commander_duel", host_name: "Chosen host", expires_at: "2099-01-01" }] : [],
          friends: body.target_friend_id === friend ? [{ id: friend, display_name: "Rowan",
            status: "received", expires_at: "2099-01-01" }] : [],
        });
      }
      default:
        if (path.endsWith("/accept") || path.endsWith("/join")) actions.push(path);
        return route.fulfill({ status: 404, json: { detail: "Unavailable." } });
    }
  });
  const lobby = page.waitForRequest("**/api/v1/me");
  await page.goto("/");
  const selector = (await lobby).headers()["x-commander-tab"];
  expect(selector).toMatch(/^[a-f0-9]{32}$/);
  await expect.poll(() => page.evaluate(async id =>
    (await navigator.locks.query()).held?.some(lock => lock.name === "np:account-view:" + id), selector)).toBe(true);

  for (const [path, restore, name] of [
    ["invitations/" + invitation, "invitation:" + invitation, "Chosen host"],
    ["friend-requests/" + friend, "friend-request:" + friend, "Rowan"],
  ] as const) {
    const tab = await context.newPage();
    const boot = tab.waitForRequest("**/api/v1/me");
    await tab.goto("/#/" + path);
    const headers = (await boot).headers();
    expect(headers["x-commander-restore"]).toBe(restore);
    expect(headers["x-commander-tab"]).not.toBe(selector);
    const prompt = tab.locator(".social-invite-toast");
    await expect(prompt).toContainText(name);
    await expect(prompt.getByRole("button", { name: "Accept" })).toBeVisible();
    expect(actions).toEqual([]);
    await tab.close();
  }

  const ordinary = await context.newPage();
  const malformed = ordinary.waitForRequest("**/api/v1/me");
  await ordinary.goto("/#/invitations/" + invitation.toUpperCase());
  expect((await malformed).headers()["x-commander-restore"]).toBe("0");
  await ordinary.close();

  const duplicate = await context.newPage();
  await duplicate.addInitScript(id => sessionStorage.setItem("commander-browser-tab", id), selector);
  const boot = duplicate.waitForRequest("**/api/v1/me");
  await duplicate.goto("/#/invitations/" + invitation);
  const headers = (await boot).headers();
  expect(headers["x-commander-restore"]).toBe("0");
  expect(headers["x-commander-tab"]).not.toBe(selector);
  expect(await page.evaluate(() => sessionStorage.getItem("commander-browser-tab"))).toBe(selector);
  expect(actions).toEqual([]);
});

test("Discord links select only projected invitations and notifications can be muted before setup", async ({ page }) => {
  const key = "a".repeat(32);
  const guest = { guest_id: "1".repeat(32), display_name: "Player", discord_linked: true, expires_at: "2099-01-01" };
  const invite = { kind: "seat", format_profile: "commander_duel", expires_at: "2099-01-01" };
  const writes: unknown[] = [];
  const joins: string[] = [];
  let enabled = true;
  const social = {
    available: false, private_notices: false, notifications_enabled: true, offline_invites: true, friend_requests: true,
  };
  await page.addInitScript(() => { document.cookie = "commander_csrf=mock; Path=/"; });
  await page.route("**/api/v1/**", async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    switch (path) {
      case "/api/v1/system": return route.fulfill({ json: { card_data: { ready: true } } });
      case "/api/v1/me": return route.fulfill({ json: { guest } });
      case "/api/v1/auth/providers": return route.fulfill({ json: { discord: true } });
      case "/api/v1/me/decks": return route.fulfill({ json: { decks: [] } });
      case "/api/v1/me/games": return route.fulfill({ json: { games: [] } });
      case "/api/v1/me/table-preferences":
        return route.fulfill({ json: { guest_id: guest.guest_id, preferences: {}, colors: null } });
      case "/api/v1/me/presence":
        return route.fulfill({ json: { available: true, invites: [
          { ...invite, id: "b".repeat(32), host_name: "Other" }, { ...invite, id: key, host_name: "Chosen" },
        ] } });
      case "/api/v1/me/discord-social":
        if (request.method() === "PUT") {
          writes.push(request.postDataJSON());
          Object.assign(social, request.postDataJSON());
        }
        return route.fulfill({ json: social });
      case "/api/v1/me/discord-invites":
        if (request.method() === "PUT") {
          writes.push(request.postDataJSON());
          enabled = request.postDataJSON().enabled;
        }
        return route.fulfill({ json: { available: false, enabled } });
      default:
        if (path.endsWith("/accept") || path.endsWith("/join")) joins.push(path);
        return route.fulfill({ status: 404, json: { detail: "Unavailable." } });
    }
  });
  await page.goto("/#/invitations/" + key);
  const prompt = page.locator(".social-invite-toast");
  await expect(prompt).toContainText("Chosen");
  await page.goto("/#/invitations/" + "c".repeat(32));
  await expect(prompt).toContainText("unavailable for this account");
  await expect(prompt.getByRole("button", { name: "Accept" })).toHaveCount(0);
  await prompt.getByRole("link", { name: "Return to lobby" }).click();
  expect(joins).toEqual([]);
  await account(page);
  const settings = page.getByRole("region", { name: "Private Discord notifications" });
  const master = settings.getByRole("checkbox", { name: "Send me Discord notifications" });
  const online = settings.getByRole("checkbox", { name: "Notify me about online game invitations" });
  const friend = settings.getByRole("checkbox", { name: "Notify me about friend requests" });
  const discord = settings.getByRole("checkbox", { name: "Let friends invite me when I’m online on Discord" });
  await expect(settings).toContainText("Private threads are currently unavailable");
  await expect(settings).toContainText("Manage Threads");
  await expect(settings).not.toContainText("#looking-for-game");
  await settings.getByText("When threads close").click();
  await expect(settings).toContainText("seven days from creation");
  await expect(master).toBeChecked();
  await expect(online).toBeChecked();
  await expect(friend).toBeChecked();
  await expect(discord).toBeChecked();
  await expect(settings).toContainText("Discord status checks are unavailable");
  await expect(settings).toContainText("Idle, Do Not Disturb and Invisible don’t count");
  expect(writes).toEqual([]);
  // Simulate another tab changing the stored preference after this dialog loaded.
  social.offline_invites = false;
  await master.click();
  await expect(settings).toContainText("Discord notifications are muted");
  await expect(online).toBeChecked();
  await expect(friend).toBeChecked();
  await expect(discord).not.toBeChecked();
  await discord.click();
  await expect(discord).toBeChecked();
  await discord.click();
  await expect(discord).not.toBeChecked();
  await expect(discord).toBeEnabled();
  await page.getByRole("button", { name: "Close account settings" }).click();
  await account(page);
  await expect(master).not.toBeChecked();
  await expect(discord).not.toBeChecked();
  await expect(discord).toBeEnabled();
  await online.click();
  await expect(online).not.toBeChecked();
  await friend.click();
  await expect(friend).not.toBeChecked();
  await expect(master).not.toBeChecked();
  await expect.poll(() => writes).toEqual([
    { notifications_enabled: false },
    { offline_invites: true },
    { offline_invites: false },
    { enabled: false },
    { friend_requests: false },
  ]);
});

test("switching from a same-name account retains only the public link and requires explicit acceptance", async ({ page }) => {
  const key = "a".repeat(32);
  const owner = "1".repeat(32);
  const guestId = "2".repeat(32);
  const roomId = "3".repeat(32);
  const room = {
    room_id: roomId, owner_guest_id: owner, status: "open", game_id: null, visibility: "invite",
    format_profile: "commander_duel", seat_count: 2, spectator: false,
    seats: ["A", "B"].map((seat, index) => ({
      seat, guest_id: index ? guestId : owner, display_name: index ? "Player" : "Chosen host",
      mine: index === 1, ready: false, deck: null,
    })),
  };
  let active = "4".repeat(32);
  const accepted: string[] = [];
  const intended = { id: key, kind: "seat", host_name: "Chosen host", format_profile: "commander_duel", expires_at: "2099-01-01" };
  const unrelated = { ...intended, id: "b".repeat(32), host_name: "Other host" };
  await page.addInitScript(() => { document.cookie = "commander_csrf=mock; Path=/"; });
  await page.route("**/api/v1/**", async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    switch (path) {
      case "/api/v1/system": return route.fulfill({ json: { card_data: { ready: true } } });
      case "/api/v1/me": return active
        ? route.fulfill({ json: { guest: { guest_id: active, display_name: "Player", discord_linked: true, expires_at: "2099-01-01" } } })
        : route.fulfill({ status: 401, json: { detail: "Sign in." } });
      case "/api/v1/auth/providers": return route.fulfill({ json: { discord: true } });
      case "/api/v1/auth/logout":
        active = "";
        return route.fulfill({ json: { signed_out: true } });
      case "/api/v1/auth/discord/start":
        return route.fulfill({ json: { authorization_url: "/fixture/discord" } });
      case "/api/v1/me/games": return route.fulfill({ json: { games: [] } });
      case "/api/v1/me/decks": return route.fulfill({ json: { decks: [] } });
      case "/api/v1/me/table-preferences":
        return route.fulfill({ json: { guest_id: active, preferences: {}, colors: null } });
      case "/api/v1/me/discord-invites":
        return route.fulfill({ json: { available: true, enabled: false } });
      case "/api/v1/me/presence": {
        const targeted = active === guestId && request.postDataJSON().target_invite_id === key && !accepted.length;
        return route.fulfill({ json: { available: true, invites: targeted ? [intended, unrelated] : [unrelated] } });
      }
      case "/api/v1/me/invites/" + key + "/accept":
        accepted.push(active);
        return route.fulfill({ json: { room } });
      case "/api/v1/rooms/" + roomId: return route.fulfill({ json: { room } });
      default: return route.fulfill({ status: 404, json: { detail: "Unavailable." } });
    }
  });
  await page.route("**/fixture/discord", route => {
    active = guestId;
    return route.fulfill({ status: 303, headers: { location: "/" } });
  });
  await page.goto("/#/invitations/" + key);
  const prompt = page.locator(".social-invite-toast");
  await expect(prompt).toContainText("unavailable for this account");
  await expect(prompt).not.toContainText("Chosen host");
  await account(page);
  const signedOut = page.waitForRequest("**/api/v1/me");
  await page.getByTestId("account-dialog").getByTestId("sign-out").click();
  expect((await signedOut).headers()["x-commander-restore"]).toBe("0");
  await expect(page.getByTestId("create-guest")).toBeVisible();
  await expect(page).toHaveURL(new RegExp("/#/invitations/" + key + "$"));
  await page.getByRole("button", { name: "Sign in with Discord", exact: true }).click();
  await expect(prompt).toContainText("Chosen host");
  expect(accepted).toEqual([]);
  await prompt.getByRole("button", { name: "Accept" }).click();
  await expect.poll(() => page.evaluate(() => sessionStorage.getItem("commander-room"))).toBe(roomId);
  expect(accepted).toEqual([guestId]);
});

test("private friend links match only received requests and require explicit action in the inbox", async ({ page }) => {
  const key = "f".repeat(32);
  const sent = "b".repeat(32);
  const guest = { guest_id: "1".repeat(32), display_name: "Player", discord_linked: true, expires_at: "2099-01-01" };
  const incoming = { id: key, display_name: "Rowan", status: "received", expires_at: "2099-01-01" };
  const outgoing = { ...incoming, id: sent, display_name: "Mina", status: "sent" };
  const actions: string[] = [];
  let people = [incoming, outgoing];
  const consent = {
    available: true, private_notices: true, notifications_enabled: true, friend_requests: true, offline_invites: false,
  };
  await page.addInitScript(() => { document.cookie = "commander_csrf=mock; Path=/"; });
  await page.route("**/api/v1/**", async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const ok = (json: object) => route.fulfill({ json });
    switch (path) {
      case "/api/v1/system": return ok({ card_data: { ready: true } });
      case "/api/v1/me": return ok({ guest });
      case "/api/v1/auth/providers": return ok({ discord: true });
      case "/api/v1/me/games": return ok({ games: [] });
      case "/api/v1/me/decks": return ok({ decks: [] });
      case "/api/v1/me/table-preferences":
        return ok({ guest_id: guest.guest_id, preferences: {}, colors: null });
      case "/api/v1/me/discord-invites": return ok({ available: true, enabled: false });
      case "/api/v1/me/discord-social":
        if (request.method() === "PUT") Object.assign(consent, request.postDataJSON());
        return ok(consent);
      case "/api/v1/me/presence":
        return ok({ available: true, invites: [{ id: "a".repeat(32), kind: "seat", format_profile: "commander_duel",
          host_name: "Other table", expires_at: "2099-01-01" }],
          friends: request.postDataJSON().target_friend_id || request.postDataJSON().include_friends ? people : [] });
      case "/api/v1/me/profile/friends/" + key + "/accept":
        actions.push(path);
        people = [{ ...incoming, status: "accepted" }, outgoing];
        return ok({ friendship: { id: key, status: "accepted" } });
      case "/api/v1/me/profile/friends/" + sent:
      case "/api/v1/me/profile/friends/" + key:
        actions.push(new URL(request.url()).search);
        people = people.filter(person => !path.endsWith(person.id));
        return ok({ friendship: null });
      default: return route.fulfill({ status: 404, json: { detail: "Unavailable." } });
    }
  });
  await page.goto("/#/friend-requests/" + sent);
  const prompt = page.locator(".social-invite-toast");
  await expect(prompt).toContainText("unavailable for this account");
  await expect(prompt).not.toContainText("Other table");
  await expect(prompt.getByRole("button")).toHaveCount(0);
  await page.goto("/#/friend-requests/" + key);
  await expect(prompt).toContainText("Rowan");
  expect(actions).toEqual([]);
  await prompt.getByRole("button", { name: "Accept" }).click();
  await expect(page).toHaveURL(/#\/inbox$/);
  const inbox = page.locator(".social-inbox");
  await expect(inbox).toContainText("Other table");
  await inbox.getByRole("button", { name: "Cancel request" }).click();
  await inbox.getByRole("button", { name: "Remove friend" }).click();
  await expect(inbox).toContainText("No friends or requests yet.");
  expect(actions).toEqual(["/api/v1/me/profile/friends/" + key + "/accept", "?expected=sent", "?expected=accepted"]);
  await account(page);
  const discord = page.getByRole("checkbox", { name: "Let friends invite me when I’m online on Discord" });
  const notices = page.getByRole("checkbox", { name: /Notify me about friend requests/ });
  await expect(discord).not.toBeChecked();
  await discord.click();
  await expect(discord).toBeChecked();
  const master = page.getByRole("checkbox", { name: "Send me Discord notifications" });
  await expect(notices).toBeChecked();
  await master.click();
  await expect(master).not.toBeChecked();
  await expect(discord).toBeChecked();
  await expect(notices).toBeChecked();
  await master.click();
  await expect(master).toBeChecked();
  await expect.poll(() => consent.notifications_enabled && consent.friend_requests && consent.offline_invites).toBe(true);
});
