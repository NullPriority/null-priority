import { expect, test, type Page } from "@playwright/test";
import type { PlayerProfile, PublicGame } from "../src/api.ts";
import { evidence, startPlaytestPod } from "./support/playtest.ts";

async function createGuest(page: Page, name: string) {
  await page.getByTestId("display-name").fill(name);
  await page.getByTestId("create-guest").click();
}

test("Games and profile history show summaries while replay trust is checked", async ({ page }) => {
  let finishDirectory = () => {};
  let finishProfile = () => {};
  const directoryCheck = new Promise<void>((resolve) => { finishDirectory = resolve; });
  const profileCheck = new Promise<void>((resolve) => { finishProfile = resolve; });
  const oldId = "6".repeat(32);
  const currentId = "7".repeat(32);
  const created_at = "2026-11-28T12:00:00Z";
  const newest: PublicGame = {
    game_id: currentId, created_at, status: "paused", host: "Fast listing fixture", seat_count: 2,
    format_profile: "commander_duel", visibility: "public", can_rejoin: true,
  };
  const old: PublicGame = { ...newest, game_id: oldId };
  const profile: PlayerProfile = {
    guest: { guest_id: "4".repeat(32), display_name: "History fixture", expires_at: "2099-01-01" },
    games: [{
      game_id: currentId, room_id: "5".repeat(32), status: "complete", created_at,
      format_profile: "commander_duel", player_count: 2, deck: null, seat: "A", outcome: "win", can_open: true,
    }],
    stats: { games: 1, wins: 1, losses: 0, draws: 0 },
    lifetime: { completed: 1, wins: 1, losses: 0, draws: 0, pending: 0, unavailable: 0, aborted: 0, unfinished: 0 },
  };
  await page.route((url) => url.pathname === "/api/v1/public/games", async (route) => {
    const summary = new URL(route.request().url()).searchParams.get("availability") === "summary";
    if (!summary) await directoryCheck;
    await route.fulfill({ json: { games: [newest, summary ? old : {
      ...old, can_rejoin: false, open_block: "game_rules_build_required",
    }] } });
  });
  await page.route((url) => url.pathname === "/api/v1/me/profile", async (route) => {
    const summary = new URL(route.request().url()).searchParams.get("availability") === "summary";
    if (!summary) await profileCheck;
    await route.fulfill({ json: profile });
  });
  try {
    await page.goto("/#/public");
    await createGuest(page, "History fixture");
    const currentRow = page.locator(`li[data-game-id="${currentId}"]`);
    const oldRow = page.locator(`li[data-game-id="${oldId}"]`);
    await expect(currentRow).toContainText("Fast listing fixture");
    await expect(page.getByText("Checking game availability…", { exact: true })).toBeVisible();
    await expect(currentRow.getByRole("button")).toHaveCount(0);
    await expect(currentRow.getByRole("link")).toHaveCount(0);
    finishDirectory();
    await expect(currentRow.getByRole("button", { name: "Rejoin game" })).toBeVisible();
    await expect(oldRow).toContainText("Original rules build required");
    await expect(oldRow.getByRole("button")).toHaveCount(0);
    await expect(oldRow.getByRole("link")).toHaveCount(0);

    await page.getByRole("link", { name: "Your profile", exact: true }).click();
    const history = page.getByRole("region", { name: "Recent games", exact: true });
    await expect(history.getByText(/Seat A · Complete · Win/)).toBeVisible();
    await expect(history.getByRole("status")).toHaveText("Checking game availability…");
    await expect(history.getByRole("button", { name: /View game/ })).toHaveCount(0);
    finishProfile();
    await expect(history.getByRole("button", { name: /View game/ })).toBeVisible();
    await expect(history.getByRole("status")).toHaveCount(0);
  } finally {
    finishDirectory();
    finishProfile();
  }
});

test("@browser-rules a shareable invite survives guest sign-in and opens the seat form on a phone", async ({ page, browser, baseURL }, info) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await createGuest(page, "Invite host");
  await page.getByTestId("create-room").click();
  const code = await page.getByTestId("room-invite").textContent();
  expect(code).toBeTruthy();
  await expect(page.getByRole("button", { name: "Copy invite link" })).toBeInViewport();
  expect(await page.evaluate(() => document.documentElement.scrollWidth
    - document.documentElement.clientWidth)).toBeLessThanOrEqual(0);
  await evidence(page, info, "host-invite-phone");

  const other = await browser.newContext({ baseURL, viewport: { width: 390, height: 844 } });
  try {
    const invited = await other.newPage();
    await invited.goto("/#/invite/" + code);
    await expect(invited.getByRole("heading", { name: "You’re invited" })).toBeVisible();
    await expect(invited.getByTestId("display-name")).toBeInViewport();
    await evidence(invited, info, "invite-welcome-phone");
    await createGuest(invited, "Invited pilot");
    await expect(invited.getByTestId("invite-code")).toHaveValue(code!);
    await expect(invited.getByTestId("join-room")).toBeInViewport();
    await expect(invited.getByTestId("create-room")).toHaveCount(0);
    await evidence(invited, info, "invite-phone");
    await invited.getByTestId("join-room").click();
    await expect(invited.getByTestId("submit-deck")).toBeVisible();
    await expect(invited).toHaveURL(baseURL + "/");
  } finally {
    await other.close();
  }
});

test("@browser-rules the copied invite link works when pasted into the lobby", async ({ page, context, browser, baseURL }, info) => {
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto("/");
  await createGuest(page, "Invite host");
  await page.getByTestId("create-room").click();
  await page.getByRole("button", { name: "Copy invite link" }).click();
  const link = await page.evaluate(() => navigator.clipboard.readText());
  const invite = await page.getByTestId("room-invite").textContent();
  expect(link).toBe(baseURL + "/#/invite/" + invite);

  const other = await browser.newContext({ baseURL, viewport: { width: 1280, height: 800 } });
  try {
    const spectator = await other.newPage();
    await spectator.goto("/");
    await createGuest(spectator, "Guest spectator");
    await expect(spectator.getByTestId("invite-code")).toBeVisible();
    await evidence(spectator, info, "lobby-desktop");

    const code = spectator.getByTestId("invite-code");
    const watch = spectator.getByTestId("watch-room");
    const requests: string[] = [];
    spectator.on("request", (request) => {
      if (request.method() === "POST" && new URL(request.url()).pathname === "/api/v1/rooms/watch") {
        requests.push(request.url());
      }
    });
    await code.fill(link.replace(baseURL!, "https://another-quorune.invalid"));
    await watch.click();
    await expect(spectator.getByRole("alert")).toHaveText("Paste an invite code or a link from this Null Priority site.");
    expect(requests).toHaveLength(0);
    await code.fill(link);
    const response = spectator.waitForResponse((item) =>
      item.request().method() === "POST" && new URL(item.url()).pathname === "/api/v1/rooms/watch",
    );
    await watch.click();
    const joined = await response;
    expect(joined.status()).toBe(200);
    expect(joined.request().postDataJSON()).toEqual({ invite_code: invite });
    await expect(spectator.getByTestId("watch-mode")).toBeVisible();
    await expect(spectator.getByTestId("submit-deck")).toHaveCount(0);
  } finally {
    await other.close();
  }
});

test("@browser-rules public games are discoverable and private games require an invite", async ({ page, browser, baseURL }, info) => {
  test.setTimeout(180_000);
  const decks = Array.from({ length: 2 }, () => ({ commander: "Yargle and Multani", cards: "99 Swamp" }));
  const privateGame = await startPlaytestPod(browser, decks, 472, undefined, undefined, undefined, async (host) => {
    await host.getByLabel("Table visibility").selectOption("invite");
  });
  try {
    const publicGame = await startPlaytestPod(browser, decks, 473, undefined, undefined, undefined, async (host) => {
      await host.getByLabel("Table visibility").selectOption("public");
    });
    try {
      const privateId = await privateGame.pages[0].locator(".game-shell").getAttribute("data-game-id");
      const publicId = await publicGame.pages[0].locator(".game-shell").getAttribute("data-game-id");
      expect(privateId).toBeTruthy();
      expect(publicId).toBeTruthy();

      await page.setViewportSize({ width: 390, height: 844 });
      await page.goto("/#/public");
      await createGuest(page, "Public spectator");
      const publicRow = page.locator("li[data-game-id=" + JSON.stringify(publicId) + "]");
      await expect(publicRow.getByRole("link", { name: "Spectator link" })).toHaveAttribute("href", "#/watch/" + publicId);
      await expect(page.locator('a[href="#/watch/' + privateId + '"]')).toHaveCount(0);
      await evidence(page, info, "public-list-phone");

      await page.goto("/#/watch/" + privateId);
      await expect(page.getByText("That game is unavailable.")).toBeVisible();
      await expect(page.getByRole("button", { name: "Watch game" })).toHaveCount(0);

      const other = await browser.newContext({ baseURL });
      try {
        const spectator = await other.newPage();
        await spectator.goto("/#/watch/" + publicId);
        await createGuest(spectator, "Invited public viewer");
        await expect(spectator.getByRole("heading", { name: "Watch a game", exact: true })).toBeVisible();
        await spectator.getByRole("button", { name: "Watch game" }).click();
        await expect(spectator.getByTestId("watch-mode")).toBeVisible();
        await expect(spectator.getByTestId("own-hand")).toHaveCount(0);
      } finally {
        await other.close();
      }
    } finally {
      await Promise.all(publicGame.contexts.map((context) => context.close()));
    }
  } finally {
    await Promise.all(privateGame.contexts.map((context) => context.close()));
  }
});
