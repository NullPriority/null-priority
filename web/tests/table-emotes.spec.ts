import { expect, test, type Page } from "@playwright/test";
import { startRoomGame } from "./support/startup";

async function enter(page: Page, name: string, route = "/") {
  await page.goto(route);
  await page.getByTestId("display-name").fill(name);
  await page.getByTestId("create-guest").click();
  await expect(page.getByRole("heading", { name: "Find your table", exact: true })).toBeVisible();
}

async function deck(page: Page, commander: string, land: string) {
  await page.getByTestId("deck-paste-toggle").click();
  await page.getByTestId("deck-name").fill("Emote test deck");
  await page.getByTestId("commander-name").fill(commander);
  await page.getByTestId("deck-list").fill("Commander:\n1 " + commander + "\n\nMainboard:\n99 " + land);
  await page.getByTestId("submit-deck").click();
  await page.getByRole("button", { name: "Save as private", exact: true }).click();
  await expect(page.getByRole("button", { name: "Change deck", exact: true })).toBeVisible();
}

function menu(page: Page) {
  return page.locator("details.table-emote-menu");
}

async function emoteStatus(page: Page, gameId: string) {
  return page.evaluate(async (id) => {
    const module = "/src/api.ts";
    const { ApiError, request } = await import(module);
    try {
      await request("/api/v1/games/" + id + "/emotes", {
        method: "POST", body: JSON.stringify({ preset: "good_game" }),
      });
      return 201;
    } catch (error) {
      if (error instanceof ApiError) return error.status;
      throw error;
    }
  }, gameId);
}

async function journalCounts(page: Page, gameId: string) {
  return page.evaluate(async (id) => {
    const module = "/src/api.ts";
    const { api } = await import(module);
    const { game } = await api.game(id);
    return { revision: game.state_revision, commands: game.commands, decisions: game.decisions, events: game.events };
  }, gameId);
}

test("@browser-lifecycle table emotes keep mute preferences private and spectators read only", async ({ browser }) => {
  test.setTimeout(150_000);
  const contexts = await Promise.all(Array.from({ length: 3 }, () =>
    browser.newContext({ viewport: { width: 1440, height: 840 } })));
  try {
    for (const context of contexts) await context.route("**/api/v1/cards/*/image?*", (route) => route.abort());
    const [host, pilot, observer] = await Promise.all(contexts.map((context) => context.newPage()));
    await Promise.all([enter(host, "Emote host"), enter(pilot, "Emote pilot")]);
    await host.getByTestId("room-size").selectOption("2");
    await host.getByLabel("Table visibility").selectOption("public");
    await host.getByTestId("create-room").click();
    const invite = await host.getByTestId("room-invite").textContent();
    expect(invite).toBeTruthy();
    await pilot.getByTestId("invite-code").fill(invite!);
    await pilot.getByTestId("seat-select").selectOption("B");
    await pilot.getByTestId("join-room").click();
    await Promise.all([deck(host, "Yargle and Multani", "Swamp"), deck(pilot, "Adeline, Resplendent Cathar", "Plains")]);
    await startRoomGame(host);
    await expect(host.getByTestId("connection-label")).toHaveText("Connected");
    await expect(pilot.getByTestId("connection-label")).toHaveText("Connected");
    const gameId = (await host.locator(".game-shell").getAttribute("data-game-id"))!;
    const before = await journalCounts(host, gameId);

    await enter(observer, "Emote observer", "/#/public");
    const gameRow = observer.getByRole("listitem").filter({ hasText: "Hosted by Emote host" });
    await gameRow.getByRole("button", { name: "Watch game", exact: true }).click();
    await expect(observer.getByTestId("watch-mode")).toBeVisible();
    await menu(observer).locator("summary").click();
    await expect(menu(observer)).toContainText("Watching only");
    await expect(menu(observer).getByRole("group", { name: "Send an emote" })).toHaveCount(0);
    expect(await emoteStatus(observer, gameId)).toBe(403);
    await menu(observer).locator("summary").click();

    await menu(host).locator("summary").click();
    const nice = menu(host).getByRole("button", { name: "Nice play", exact: true });
    const accepted = host.waitForResponse((response) => response.request().method() === "POST"
      && new URL(response.url()).pathname.endsWith("/emotes"));
    await nice.click();
    expect((await accepted).status()).toBe(201);
    await expect(nice).toBeDisabled();
    expect(await emoteStatus(host, gameId)).toBe(429);

    const latest = (page: Page) => page.getByTestId("table-emote-latest");
    await expect(latest(pilot)).toHaveText("Seat A · Nice play");
    await expect(latest(observer)).toHaveText("Seat A · Nice play");
    await expect(menu(pilot)).not.toHaveAttribute("open", "");
    await expect(menu(observer)).not.toHaveAttribute("open", "");
    await menu(host).locator("summary").click();
    await expect(latest(host)).toBeVisible();

    const pilotPosts: string[] = [];
    pilot.on("request", (http) => {
      if (http.method() === "POST" && new URL(http.url()).pathname.endsWith("/emotes")) pilotPosts.push(http.url());
    });
    await menu(pilot).locator("summary").click();
    const muteHost = menu(pilot).getByRole("button", { name: "Mute Seat A" });
    await muteHost.click();
    await expect(muteHost).toHaveAttribute("aria-pressed", "true");
    await expect(latest(pilot)).toBeHidden();
    await expect(latest(host)).toHaveText("Seat A · Nice play");
    await expect(latest(observer)).toHaveText("Seat A · Nice play");
    expect(pilotPosts).toHaveLength(0);
    await pilot.reload();
    await menu(pilot).locator("summary").click();
    await expect(muteHost).toHaveAttribute("aria-pressed", "true");
    await expect(latest(pilot)).toBeHidden();

    await pilot.setViewportSize({ width: 390, height: 700 });
    const thanks = menu(pilot).getByRole("button", { name: "Thanks", exact: true });
    await expect(thanks).toBeVisible();
    await thanks.click();
    await expect(latest(host)).toHaveText("Seat B · Thanks");
    await expect(latest(observer)).toHaveText("Seat B · Thanks");
    expect(await journalCounts(host, gameId)).toEqual(before);
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});
