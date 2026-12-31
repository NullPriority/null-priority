import { expect, test } from "@playwright/test";
import type { PlayerProfile, ProfileActivity, ProfileSummary, ProfileVisibility } from "../src/api.ts";

test.use({ locale: "en-US" });

test("private results, discoverability and public follows stay in their own views", async ({ page }, info) => {
  const guest = { guest_id: "1".repeat(32), display_name: "Table owner", expires_at: "2099-01-01", discord_linked: true };
  const ownId = "2".repeat(32);
  const peer: ProfileSummary = { id: "3".repeat(32), display_name: "Mora, Stormcaller", following: false };
  const gameId = "4".repeat(32);
  const privateDeck = "Private commander deck";
  const friendshipId = "7".repeat(32);
  const activity: ProfileActivity = {
    totals: {
      combat_damage_dealt: 1234, commander_damage_dealt: 23, spells_cast: 72, lands_played: 38,
      turns_played: 19, cards_drawn: 37, never_render_this: 999,
      damage_prevented: 0, battle_damage_dealt: 11, stack_copies: 2, mana_paid_for_cast_spells: 156,
      battle_protector_assignments: 2, life_gained_by_logged_effects: 8,
    },
    analyzed_games: 8, pending_games: 2, unavailable_games: 1,
    progression: { level: 3, xp: 140, level_start_xp: 100, next_level_xp: 180 },
  };
  const ownerActivity: ProfileActivity = { ...activity, totals: { ...activity.totals, creatures_cast: 8 } };
  const profile: PlayerProfile = {
    guest,
    activity: ownerActivity,
    stats: { games: 1, wins: 1, losses: 0, draws: 0 },
    lifetime: { completed: 9, wins: 4, losses: 4, draws: 1, pending: 0, unavailable: 1, aborted: 1, unfinished: 1 },
    games: [{
      game_id: gameId, room_id: "5".repeat(32), status: "complete", created_at: "2026-11-26T12:00:00Z",
      format_profile: "commander_multiplayer", player_count: 3, seat: "A", can_open: true, outcome: "win",
      deck: { id: "6".repeat(32), name: privateDeck, commanders: ["Yargle and Multani"] },
    }],
  };
  const visibility: ProfileVisibility = { id: null, display_name: guest.display_name, public: false };
  const writes: unknown[] = [];
  const searches: string[] = [];
  let profileReads = 0;

  await page.setViewportSize({ width: 1440, height: 900 });
  await page.addInitScript(() => { document.cookie = "commander_csrf=fixture-csrf; Path=/"; });
  await page.route("**/api/v1/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname;
    if (["PATCH", "PUT", "DELETE"].includes(request.method())) {
      expect(await request.headerValue("x-csrf-token")).toBe("fixture-csrf");
    }
    if (path === "/api/v1/system") return route.fulfill({ json: { card_data: { ready: true } } });
    if (path === "/api/v1/me") return route.fulfill({ json: { guest } });
    if (path === "/api/v1/me/table-preferences") {
      return route.fulfill({ json: { guest_id: guest.guest_id, preferences: {}, colors: null } });
    }
    if (path === "/api/v1/me/profile") {
      if (url.searchParams.get("availability") !== "summary") profileReads++;
      return route.fulfill({ json: profileReads > 1
        ? { ...profile, activity: { ...ownerActivity, analyzed_games: 10, pending_games: 0 } }
        : profile });
    }
    if (path === "/api/v1/me/profile/community") {
      return route.fulfill({ json: { profile: visibility, following: peer.following ? [peer] : [] } });
    }
    if (path === "/api/v1/me/profile/visibility") {
      expect(request.method()).toBe("PATCH");
      const body = request.postDataJSON();
      writes.push(body);
      visibility.public = body.public;
      visibility.id = body.public ? ownId : null;
      return route.fulfill({ json: { profile: visibility } });
    }
    if (path === "/api/v1/profiles") {
      const query = url.searchParams.get("q") ?? "";
      searches.push(query);
      const available = visibility.public
        ? [peer, { id: ownId, display_name: guest.display_name, following: false }]
        : [peer];
      return route.fulfill({ json: { profiles: available.filter((row) => row.display_name.toLowerCase().includes(query.toLowerCase())) } });
    }
    if (path === "/api/v1/profiles/" + ownId && visibility.public) {
      return route.fulfill({ json: { profile: { id: ownId, display_name: guest.display_name, following: false }, activity } });
    }
    if (path === "/api/v1/profiles/" + peer.id) {
      return route.fulfill({ json: { profile: peer, activity } });
    }
    if (path === "/api/v1/profiles/" + peer.id + "/friend") {
      expect(request.method()).toBe("PUT");
      peer.friendship = { id: friendshipId, status: "sent" };
      return route.fulfill({ json: { friendship: peer.friendship } });
    }
    if (path === "/api/v1/me/profile/friends/" + friendshipId) {
      expect(request.method()).toBe("DELETE");
      peer.friendship = null;
      return route.fulfill({ json: { friendship: null } });
    }
    if (path === "/api/v1/profiles/" + peer.id + "/follow") {
      writes.push(request.method());
      peer.following = request.method() === "PUT";
      return route.fulfill({ json: { following: peer.following } });
    }
    return route.fulfill({ status: 404, json: { detail: "Fixture route unavailable." } });
  });

  await page.goto("/#/profile");
  const personal = page.getByRole("region", { name: guest.display_name });
  const discoverable = personal.getByRole("checkbox", { name: "Make my profile discoverable" });
  await expect(discoverable).not.toBeChecked();
  await expect(personal.getByRole("link", { name: "View your public profile" })).toHaveCount(0);
  await page.setViewportSize({ width: 390, height: 844 });
  await expect(discoverable).toBeInViewport();
  await expect(personal.getByRole("region", { name: "Friends" })).toBeInViewport();
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.setViewportSize({ width: 1280, height: 820 });
  await expect(personal.getByRole("region", { name: "Lifetime results" })).toContainText("4 wins");
  await expect(personal.getByRole("region", { name: "Progression" })).toContainText("Level 3");
  await expect(personal.getByRole("progressbar")).toHaveAttribute("value", "40");
  const recorded = personal.getByRole("region", { name: "Recorded activity" });
  await expect(recorded.getByRole("heading", { name: "Recorded activity" })).toBeVisible();
  await expect(recorded.locator("summary")).toHaveCount(0);
  await expect(recorded.getByText("8 completed games analyzed · 2 pending · 1 unavailable")).toBeVisible();
  await expect(personal.getByRole("region", { name: "Combat" })).toContainText("1,234");
  for (const [section, label, value] of [
    ["Combat", "Incoming damage prevented", "0"],
    ["Combat", "Damage dealt to battles", "11"],
    ["Spells", "Recorded stack copies", "2"],
    ["Spells", "Mana paid for spells cast", "156"],
    ["Board", "Times assigned as battle protector", "2"],
    ["Play", "Life gained from logged effects", "8"],
  ]) {
    const metric = personal.getByRole("region", { name: section }).getByText(label, { exact: true });
    await expect(metric.locator("..").locator("dd")).toHaveText(value);
  }
  await expect(personal.getByText("Life lost from logged effects", { exact: true })).toHaveCount(0);
  await expect(personal.getByRole("region", { name: "Spells" })).toContainText("Creatures cast");
  await expect(personal.getByRole("region", { name: "Board" })).toContainText("Lands played");
  await expect(personal.getByRole("region", { name: "Play" })).toContainText("Turns played");
  const recent = personal.getByRole("region", { name: "Recent games" });
  await expect(recent).toContainText(privateDeck);
  await expect(recent.getByText("1 game · 1 win · 0 losses · 0 draws", { exact: true })).toBeVisible();
  await expect(recent.getByRole("button", { name: /View game.*Win/ })).toHaveAccessibleDescription(privateDeck + " · Yargle and Multani");
  await expect(personal.getByText("never_render_this")).toHaveCount(0);
  await personal.getByRole("button", { name: "Refresh activity" }).click();
  await expect(personal.getByText("10 completed games analyzed", { exact: false })).toBeVisible();
  await expect(personal.getByRole("button", { name: "Refresh activity" })).toHaveCount(0);
  await personal.screenshot({ path: info.outputPath("profile-desktop.png") });

  await discoverable.click();
  await expect(discoverable).toBeChecked();
  await personal.getByRole("link", { name: "View your public profile" }).click();
  const ownPublic = page.getByRole("region", { name: guest.display_name });
  await expect(ownPublic.getByRole("region", { name: "Progression" })).toBeVisible();
  await expect(ownPublic.getByRole("button", { name: "Follow", exact: true })).toHaveCount(0);
  await expect(ownPublic.getByText(privateDeck)).toHaveCount(0);
  await expect(ownPublic.getByRole("heading", { name: "Recent games" })).toHaveCount(0);

  const more = page.locator("details.np-more:not([open]) > summary");
  if (await more.isVisible()) await more.click();
  await page.getByRole("link", { name: "Find players", exact: true }).click();
  const directory = page.getByRole("region", { name: "Discover players" });
  await expect(directory.getByRole("link", { name: guest.display_name })).toBeVisible();
  await directory.getByRole("searchbox", { name: "Display name" }).fill("mora");
  await directory.getByRole("button", { name: "Search profiles" }).click();
  await expect(directory.getByRole("link", { name: guest.display_name })).toHaveCount(0);
  await directory.getByRole("link", { name: peer.display_name }).click();
  const publicProfile = page.getByRole("region", { name: peer.display_name });
  await expect(publicProfile.getByRole("region", { name: "Combat" }).getByText("Incoming damage prevented", { exact: true })).toBeVisible();
  await expect(publicProfile.getByRole("region", { name: "Spells" }).getByText("Creatures cast")).toHaveCount(0);
  await expect(publicProfile.getByText(privateDeck)).toHaveCount(0);
  await publicProfile.getByRole("button", { name: "Add friend", exact: true }).click();
  await expect(publicProfile.getByText("Request sent", { exact: true })).toBeVisible();
  await publicProfile.getByRole("button", { name: "Withdraw request", exact: true }).click();
  await expect(publicProfile.getByRole("button", { name: "Add friend", exact: true })).toBeVisible();
  await publicProfile.getByRole("button", { name: "Follow", exact: true }).click();
  await expect(publicProfile.getByRole("button", { name: "Unfollow", exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Your profile", exact: true }).click();
  await personal.getByRole("link", { name: peer.display_name }).click();
  await publicProfile.getByRole("button", { name: "Unfollow", exact: true }).click();
  await expect(publicProfile.getByRole("button", { name: "Follow", exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Your profile", exact: true }).click();
  await expect(personal.getByText("Follow a profile to save it here. No friend request needed.")).toBeVisible();
  await discoverable.click();
  await expect(discoverable).not.toBeChecked();
  await expect(personal.getByRole("link", { name: "View your public profile" })).toHaveCount(0);
  await page.goto("/#/profiles/" + ownId);
  await expect(page.getByRole("alert")).toHaveText("This public profile is unavailable.");
  expect(searches).toEqual(["", "mora"]);
  expect(writes).toEqual([{ public: true }, "PUT", "DELETE", { public: false }]);
});
