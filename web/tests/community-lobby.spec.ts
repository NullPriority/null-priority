import { expect, test, type Page } from "@playwright/test";
import { evidence, startPlaytestPod } from "./support/playtest";

async function createGuest(page: Page, name: string) {
  await page.getByTestId("display-name").fill(name);
  await page.getByTestId("create-guest").click();
}

test("@browser-rules a shareable invite survives guest sign-in and opens the seat form on a phone", async ({ page, browser, baseURL }, info) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.goto("/");
  await createGuest(page, "Invite host");
  await page.getByTestId("create-room").click();
  const code = await page.getByTestId("room-invite").textContent();
  expect(code).toBeTruthy();
  await expect(page.getByRole("button", { name: "Copy invite link" })).toBeInViewport();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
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
  const privateGame = await startPlaytestPod(browser, decks, 472);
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
      await expect(page.getByRole("link", { name: "Spectator link" })).toHaveAttribute("href", "#/watch/" + publicId);
      await expect(page.locator('a[href="#/watch/' + privateId + '"]')).toHaveCount(0);
      await evidence(page, info, "public-list-phone");

      await page.goto("/#/watch/" + privateId);
      await expect(page.getByText("That public game is unavailable.")).toBeVisible();
      await expect(page.getByRole("button", { name: "Watch game" })).toHaveCount(0);

      const other = await browser.newContext({ baseURL });
      try {
        const spectator = await other.newPage();
        await spectator.goto("/#/watch/" + publicId);
        await createGuest(spectator, "Invited public viewer");
        await expect(spectator.getByRole("heading", { name: "Watch a public game" })).toBeVisible();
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
