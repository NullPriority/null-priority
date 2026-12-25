import { expect, test } from "@playwright/test";
import type { Guest } from "../src/api.ts";

test("@browser-lifecycle @T04 normalizes a tabletop invite and restores it after canceled and linked Discord returns", async ({ page }) => {
  const invite = "A".repeat(24);
  const guest: Guest = { guest_id: "1".repeat(32), display_name: "Table owner", expires_at: "2099-01-01", discord_linked: true };
  let result: Guest | undefined;
  let link = false;
  await page.route("**/api/v1/**", async route => {
    switch (new URL(route.request().url()).pathname) {
      case "/api/v1/system": return route.fulfill({ json: { card_data: { ready: true } } });
      case "/api/v1/me": return result
        ? route.fulfill({ json: { guest: result } })
        : route.fulfill({ status: 401, json: { detail: "Sign in first." } });
      case "/api/v1/auth/providers": return route.fulfill({ json: { discord: true } });
      case "/api/v1/auth/discord/start": return route.fulfill({ json: { authorization_url: "/fixture/tabletop-discord" } });
      case "/api/v1/me/table-preferences": return route.fulfill({ json: { guest_id: result?.guest_id, preferences: {}, colors: null } });
      case "/api/v1/me/decks": return route.fulfill({ json: { decks: [] } });
      case "/api/v1/me/games": return route.fulfill({ json: { games: [] } });
      default: return route.fulfill({ status: 404, json: { detail: "Fixture route unavailable." } });
    }
  });
  await page.route("**/fixture/tabletop-discord", async route => {
    if (link) result = guest;
    await route.fulfill({ status: 303, headers: { location: link ? "/" : "/?discord_error=canceled" } });
  });
  await page.goto("/tabletop/#/invite/" + invite);
  const signIn = page.getByRole("button", { name: "Sign in with Discord", exact: true });
  await expect(signIn).toBeEnabled();
  await expect(page).toHaveURL(new RegExp("/tabletop#/invite/" + invite + "$"));
  await signIn.click();
  await expect(page.getByRole("alert")).toHaveText("Discord sign-in was canceled. Try again or continue as a guest.");
  await expect(page).toHaveURL(new RegExp("/tabletop#/invite/" + invite + "$"));
  link = true;
  await signIn.click();
  await expect(page.getByTestId("invite-code")).toHaveValue(invite);
  await expect(page).toHaveURL(new RegExp("/tabletop#/invite/" + invite + "$"));
  await page.reload();
  await expect(page.getByTestId("invite-code")).toHaveValue(invite);
  await expect(page).toHaveURL(new RegExp("/tabletop#/invite/" + invite + "$"));
  expect(await page.evaluate(() => sessionStorage.getItem("quorune:discord-return:v2"))).toBeNull();
  await page.evaluate(() => sessionStorage.setItem("quorune:discord-return:v2", '{"version":"malformed"}'));
  await page.goto("/#/decks");
  await expect(page).toHaveURL(/\/#\/decks$/);
  expect(await page.evaluate(() => sessionStorage.getItem("quorune:discord-return:v2"))).toBeNull();
});

test("@browser-lifecycle @T04 preserves watch and replay bookmarks and clears an inaccessible saved room", async ({ page }) => {
  const roomId = "2".repeat(32);
  const gameId = "3".repeat(32);
  let attemptedRestore = 0;
  await page.addInitScript(({ roomId }) => {
    if (sessionStorage.getItem("routing-witness")) return;
    sessionStorage.setItem("routing-witness", "1");
    sessionStorage.setItem("commander-room", roomId);
    sessionStorage.setItem("commander-invite:" + roomId, "V".repeat(24));
    sessionStorage.setItem("quorune:discord-return:v2", JSON.stringify({
      version: 1, renderer: "classic", hash: "#/decks",
      createdAt: Date.now(), attempt: crypto.randomUUID(),
    }));
  }, { roomId });
  await page.route("**/api/v1/**", route => {
    const pathname = new URL(route.request().url()).pathname;
    if (pathname === "/api/v1/rooms/" + roomId) {
      attemptedRestore += 1;
      return route.fulfill({ status: 403, json: { detail: "Access was revoked." } });
    }
    if (pathname === "/api/v1/system") return route.fulfill({ json: { card_data: { ready: true } } });
    if (pathname === "/api/v1/me") return route.fulfill({ json: { guest: {
      guest_id: "1".repeat(32), display_name: "Bookmark reader", expires_at: "2099-01-01", discord_linked: true,
    } } });
    if (pathname === "/api/v1/public/games/" + gameId) return route.fulfill({ json: { games: [] } });
    if (pathname === "/api/v1/games/" + gameId + "/replay-chapters") return route.fulfill({ json: {
      chapters: [{ id: "turn-10", label: "Recorded turn", kind: "turn", first_command: 8, last_command: 15 }],
      spectator: true, public_table: false,
    } });
    if (pathname === "/api/v1/me/decks") return route.fulfill({ json: { decks: [] } });
    return route.fulfill({ status: 404, json: { detail: "Fixture route unavailable." } });
  });
  await page.goto("/tabletop#/watch/" + gameId);
  await expect(page.getByRole("heading", { name: "Watch a game" })).toBeVisible();
  await expect(page.getByText("That game is unavailable.")).toBeVisible();
  await expect(page.getByRole("button", { name: "Watch game" })).toHaveCount(0);
  await page.reload();
  await expect(page).toHaveURL(new RegExp("/tabletop#/watch/" + gameId + "$"));
  await page.goto("/tabletop/#/replay/" + gameId + "/turn-10");
  await expect(page.getByRole("heading", { name: "Recorded turn" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Recorded turn" })).toBeVisible();
  expect(attemptedRestore).toBe(0);
  await page.goto("/artwork/templates/");
  await expect(page.getByRole("heading", { name: "Artwork template gallery" })).toBeVisible();
  await page.goto("/tabletop");
  await expect(page.getByRole("heading", { name: "Find your table" })).toBeVisible();
  await expect(page).toHaveURL(/\/tabletop$/);
  expect(attemptedRestore).toBe(1);
  expect(await page.evaluate(roomId => [
    sessionStorage.getItem("commander-room"), sessionStorage.getItem("commander-invite:" + roomId),
    sessionStorage.getItem("quorune:discord-return:v2"),
  ], roomId)).toEqual([null, null, null]);
});
