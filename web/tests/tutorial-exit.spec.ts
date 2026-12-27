import { expect, test, type Locator, type Page } from "@playwright/test";
import { useQuietTable } from "./support/playtest.ts";
import { openGameMenu } from "./support/startup.ts";
import { practiceGame } from "./support/tableAuth.ts";

async function course(page: Page) {
  await page.setViewportSize({ width: 1440, height: 880 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.route("**/api/v1/cards/*/image?*", route => route.abort());
  const exits: string[] = [];
  page.on("request", request => {
    if (request.method() === "DELETE" && request.url().endsWith("/room-membership")) {
      exits.push(new URL(request.url()).pathname);
    }
  });
  await page.goto("/tabletop#/tutorials");
  await page.getByTestId("display-name").fill("Lesson exits");
  await page.getByTestId("create-guest").click();
  const learn = page.getByRole("link", { name: "Learn to play", exact: true });
  await expect(learn).toBeVisible();
  await useQuietTable(page);
  await learn.click();
  return exits;
}

const membership = (game: string) => "/api/v1/games/" + game + "/room-membership";

async function launch(page: Page, button: Locator, topic: string) {
  const opened = page.waitForResponse(response =>
    response.request().method() === "POST" && response.url().endsWith("/practice/learn/" + topic),
    { timeout: 105_000 });
  await button.click();
  const response = await opened;
  expect(response.status()).toBe(201);
  const { game_id, room_id } = await response.json();
  await expect(page.locator(".game-shell")).toHaveAttribute("data-game-id", game_id, { timeout: 60_000 });
  await expect.poll(() => page.evaluate(() => sessionStorage.getItem("commander-room"))).toBe(room_id);
  expect((await practiceGame(page, game_id)).practice.lesson).toBe(topic);
  return game_id as string;
}

async function checkExited(page: Page, id: string) {
  await expect.poll(async () => (await practiceGame(page, id)).status).toBe("aborted");
  expect(await page.evaluate(() => sessionStorage.getItem("commander-room"))).toBeNull();
}

test("@browser-lifecycle duel refresh preserves play and a failed exit can be retried", async ({ page }) => {
  test.setTimeout(210_000);
  const exits = await course(page);
  const id = await launch(page, page.getByRole("button", { name: "Start guided duel" }), "duel");
  await page.reload();
  await expect(page.locator(".game-shell")).toHaveAttribute("data-game-id", id, { timeout: 60_000 });
  await expect(page.getByRole("complementary", { name: "Lesson" })).toBeVisible();
  expect(exits).toEqual([]);
  await page.route("**" + membership(id), route =>
    route.fulfill({ status: 503, json: { detail: "Lesson exit temporarily unavailable." } }), { times: 1 });
  await openGameMenu(page);
  const exit = page.getByRole("button", { name: "Exit tutorial", exact: true });
  await exit.click();
  await expect(page.getByText("Lesson exit temporarily unavailable.", { exact: true })).toBeVisible();
  expect((await practiceGame(page, id)).status).toBe("active");
  expect(await page.evaluate(() => sessionStorage.getItem("commander-room"))).toBeTruthy();
  await openGameMenu(page);
  await exit.click();
  await expect(page.getByRole("heading", { name: "Learn to play", exact: true })).toBeVisible();
  await checkExited(page, id);
  expect(exits).toEqual([membership(id), membership(id)]);
});

for (const action of ["Leave room", "browser navigation"]) {
  test("@browser-lifecycle four-seat lesson closes once on " + action, async ({ page }) => {
    test.setTimeout(180_000);
    const exits = await course(page);
    const id = await launch(page, page.getByRole("button", { name: "Start four-player lesson" }), "table");
    await expect(page.getByRole("complementary", { name: "Lesson" })).toBeVisible();
    if (action === "Leave room") {
      await openGameMenu(page);
      await page.getByRole("button", { name: action, exact: true }).click();
      await expect(page.getByRole("heading", { name: "Find your table" })).toBeVisible();
    } else {
      await page.evaluate(() => { window.location.hash = "/tutorials"; });
      await expect(page.getByRole("link", { name: "Learn to play", exact: true })).toBeVisible();
    }
    await checkExited(page, id);
    expect(exits).toEqual([membership(id)]);
  });
}

test("@browser-lifecycle Academy Retry, Next chapter and Home release only the outgoing match", async ({ page }) => {
  test.setTimeout(420_000);
  const exits = await course(page);
  await page.getByRole("link", { name: "Choose a chapter" }).click();
  const first = await launch(page, page.locator("button[data-chapter=types]"), "types");
  const board = page.getByRole("complementary", { name: "Board lesson" });
  const events: string[] = [];
  page.on("response", response => {
    if (response.request().method() === "DELETE" && response.url().endsWith("/room-membership") && response.ok())
      events.push("closed");
  });
  page.on("request", request => {
    if (request.method() === "POST" && /\/practice\/learn\/(types|strike)$/.test(request.url()))
      events.push("started");
  });
  const retry = await launch(page, board.getByRole("button", { name: "Retry" }), "types");
  expect(retry).not.toBe(first);
  expect((await practiceGame(page, first)).status).toBe("aborted");
  expect((await practiceGame(page, retry)).status).toBe("active");

  // Restore the client-side final coaching step, leaving the real match active.
  async function lastStep(id: string, chapter: "types" | "strike") {
    await page.evaluate(async ({ id, chapter }) => {
      const module = "/src/tutorials/board/steps.ts";
      const { plans } = await import(module);
      sessionStorage.setItem("np:chapter:v6:" + id, String(plans[chapter].length));
    }, { id, chapter });
    await page.reload();
    await expect(board).toHaveAttribute("data-chapter", chapter, { timeout: 60_000 });
    await expect(board.getByText("Chapter complete")).toBeVisible();
  }
  await lastStep(retry, "types");
  const next = await launch(page, board.getByRole("button", { name: "Next chapter" }), "strike");
  expect(next).not.toBe(retry);
  expect((await practiceGame(page, retry)).status).toBe("aborted");
  await lastStep(next, "strike");
  await board.getByRole("button", { name: "Home", exact: true }).click();
  await expect(page.getByRole("heading", { name: "Find your table" })).toBeVisible();
  await checkExited(page, next);
  expect(exits).toEqual([membership(first), membership(retry), membership(next)]);
  expect(events).toEqual(["closed", "started", "closed", "started", "closed"]);
});
