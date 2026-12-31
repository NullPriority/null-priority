import { expect, test, type Page } from "@playwright/test";
import { openGameMenu } from "./support/startup.ts";

async function enter(page: Page, name: string) {
  await page.goto("/");
  await page.getByTestId("display-name").fill(name);
  await page.getByTestId("create-guest").click();
  await expect(page.getByRole("heading", { name: "Find your table", exact: true })).toBeVisible();
  return page.evaluate(() => {
    const tab = sessionStorage.getItem("commander-browser-tab");
    const cookies = document.cookie.split(";").map((cookie) => cookie.trim());
    const scoped = "commander_csrf_" + location.port + "=";
    const token = cookies.find((cookie) => cookie.startsWith(scoped))
      ?? cookies.find((cookie) => cookie.startsWith("commander_csrf="));
    if (!tab || !token) throw new Error("Guest session headers are missing");
    return { "X-Commander-Tab": tab, "X-CSRF-Token": decodeURIComponent(token.split("=", 2)[1]) };
  });
}

test("@browser-lifecycle a seated guest can rejoin and resume while a same-name spectator stays read-only", async ({ page, browser }) => {
  const participantContext = await browser.newContext();
  const observerContext = await browser.newContext();
  try {
    const participant = await participantContext.newPage();
    const observer = await observerContext.newPage();
    const host = await enter(page, "Resume test host");
    const player = await enter(participant, "Resume test player");
    const watcher = await enter(observer, "Resume test player");
    const created = await page.request.post("/api/v1/rooms", {
      headers: host, data: { player_count: 2, visibility: "public", seed: 17 },
    });
    expect(created.ok()).toBe(true);
    const { room, invite_code } = await created.json();
    const roomUrl = "/api/v1/rooms/" + room.room_id;
    const joined = await participant.request.post("/api/v1/rooms/join", {
      headers: player, data: { invite_code, seat: "B" },
    });
    expect(joined.ok()).toBe(true);
    const deck = { name: "Resume test deck", commander: "Yargle and Multani", decklist: "99 Swamp" };
    for (const [seatPage, headers] of [[page, host], [participant, player]] as const) {
      const submitted = await seatPage.request.put(roomUrl + "/deck", { headers, data: deck });
      expect(submitted.ok()).toBe(true);
    }
    const started = await page.request.post(roomUrl + "/start", { headers: host, data: { first_player: "A" } });
    expect(started.ok()).toBe(true);
    const { game_id } = await started.json();
    const gameUrl = "/api/v1/games/" + game_id;
    const gameRow = (seatPage: Page) => seatPage.locator("li[data-game-id=" + JSON.stringify(game_id) + "]");
    const stopped = await page.request.post(gameUrl + "/stop", { headers: host, data: { reason: "Resume test pause" } });
    expect(stopped.ok()).toBe(true);

    await observer.getByRole("link", { name: "Games", exact: true }).click();
    await expect(gameRow(observer).getByRole("button", { name: "Watch game", exact: true })).toBeVisible();
    await expect(gameRow(observer).getByRole("button", { name: "Rejoin game", exact: true })).toHaveCount(0);
    await gameRow(observer).getByRole("button", { name: "Watch game", exact: true }).click();
    await expect(observer.getByTestId("game-status")).toHaveText("Paused");
    await openGameMenu(observer);
    await expect(observer.getByTestId("resume-game")).toHaveCount(0);
    const blocked = await observer.request.post(gameUrl + "/resume", { headers: watcher, data: {} });
    expect(blocked.status()).toBe(403);

    await participant.getByRole("link", { name: "Games", exact: true }).click();
    await gameRow(participant).getByRole("button", { name: "Rejoin game", exact: true }).click();
    await expect(participant.getByTestId("game-status")).toHaveText("Paused");
    await expect(participant.getByTestId("own-hand")).toBeVisible();
    await openGameMenu(participant);
    await expect(participant.getByTestId("stop-game")).toHaveCount(0);
    const resumed = participant.waitForResponse((response) => response.request().method() === "POST"
      && new URL(response.url()).pathname === gameUrl + "/resume");
    await participant.getByTestId("resume-game").click();
    expect((await resumed).ok()).toBe(true);
    await expect(participant.getByTestId("game-status")).toHaveText("In progress");
    await expect(observer.getByTestId("game-status")).toHaveText("In progress");
    await openGameMenu(participant);
    await expect(participant.getByTestId("stop-game")).toBeVisible();
    await participant.getByTestId("stop-game").click();
    await expect(observer.getByTestId("game-status")).toHaveText("Paused");
  } finally {
    await Promise.all([participantContext.close(), observerContext.close()]);
  }
});


test("@browser-lifecycle lists playable current matches and keeps completed results in history", async ({ page }) => {
  await enter(page, "Game history visitor");
  const incompatible = "6".repeat(32);
  const finished = "7".repeat(32);
  const ready = "8".repeat(32);
  const common = {
    created_at: "2026-05-20T16:00:00Z", seat_count: 2, format_profile: "commander_duel",
    host: "Game history visitor", visibility: "public", can_rejoin: true,
  };
  await page.route("**/api/v1/public/games", (route) => route.fulfill({ json: { games: [
    { ...common, game_id: incompatible, status: "paused", open_block: "game_rules_build_required", can_rejoin: false },
    { ...common, game_id: finished, status: "complete" },
    { ...common, game_id: ready, status: "paused" },
  ] } }));
  await page.route("**/api/v1/me/profile", (route) => route.fulfill({ json: {
    guest: { display_name: "Game history visitor" },
    stats: { games: 1, wins: 1, losses: 0, draws: 0 },
    lifetime: { completed: 1, wins: 1, losses: 0, draws: 0, pending: 0, unavailable: 0, aborted: 0, unfinished: 0 },
    games: [{
      game_id: finished, room_id: "9".repeat(32), status: "complete", created_at: common.created_at,
      format_profile: common.format_profile, player_count: 2, deck: null, seat: "A", can_open: false, outcome: "win",
    }],
  } }));
  await page.getByRole("link", { name: "Games", exact: true }).click();
  const row = (id: string) => page.locator("li[data-game-id=" + JSON.stringify(id) + "]");
  await expect(row(incompatible)).toContainText("Original rules build required");
  await expect(row(incompatible).getByRole("button")).toHaveCount(0);
  await expect(row(incompatible).getByRole("link")).toHaveCount(0);
  await expect(row(ready).getByRole("button", { name: "Rejoin game" })).toBeVisible();
  await expect(row(finished)).toHaveCount(0);

  await page.getByRole("link", { name: "Your profile", exact: true }).click();
  const history = page.getByRole("region", { name: "Recent games" });
  await expect(history.getByText(/Seat A · Complete · Win/)).toBeVisible();
});
