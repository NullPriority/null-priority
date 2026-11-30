import { expect, test, type Page } from "@playwright/test";
import { projectedPacket, startPlaytestPod } from "./support/playtest";
import { openGameMenu } from "./support/startup";

async function status(page: Page, path: string) {
  return page.evaluate(async (path) => {
    const module = "/src/api.ts";
    const { request, ApiError } = await import(module);
    try {
      await request(path);
      return 200;
    } catch (error) {
      if (error instanceof ApiError) return error.status;
      throw error;
    }
  }, path);
}

async function enterViewer(page: Page, name: string, path: string) {
  await page.goto(path);
  await page.getByTestId("display-name").fill(name);
  await page.getByTestId("create-guest").click();
}

test("@browser-lifecycle an invite-only Games row requires host approval and revokes an idle watch", async ({ browser }) => {
  test.setTimeout(120_000);
  const { contexts, pages: [host, player] } = await startPlaytestPod(browser, [
    { commander: "Yargle and Multani", cards: "99 Swamp" },
    { commander: "Adeline, Resplendent Cathar", cards: "99 Plains" },
  ], 78019, { width: 1440, height: 820 }, undefined, undefined, async (owner) => {
    await owner.getByLabel("Table visibility").selectOption("invite");
    await owner.evaluate(async () => {
      const module = "/src/api.ts";
      const { api } = await import(module);
      const { guest_id: guest } = await api.tableSettings();
      await api.updateTableSettings(guest, { preferences: { autoPass: false } });
    });
  });
  const viewers = await Promise.all([browser.newContext(), browser.newContext()]);
  try {
    const gameId = (await host.locator(".game-shell").getAttribute("data-game-id"))!;
    const requestsPath = "/api/v1/games/" + gameId + "/spectator-requests";
    const statePath = "/api/v1/games/" + gameId + "/state?full=true";
    const gameRow = (page: Page) => page.locator("li[data-game-id=" + JSON.stringify(gameId) + "]");
    const [approved, declined] = await Promise.all(viewers.map((context) => context.newPage()));
    const commands: string[] = [];
    for (const observer of [approved, declined]) observer.on("request", (request) => {
      if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/commands")) {
        commands.push(request.url());
      }
    });

    await enterViewer(approved, "Approved observer", "/#/watch/" + gameId);
    await expect(approved.getByText("That game is unavailable.")).toBeVisible();
    await expect(approved.getByRole("button", { name: "Watch game", exact: true })).toHaveCount(0);
    await approved.goto("/#/public");
    await enterViewer(declined, "Declined observer", "/#/public");
    for (const observer of [approved, declined]) {
      await gameRow(observer).getByRole("button", { name: "Request to watch", exact: true }).click();
      await expect(gameRow(observer).getByText("Waiting for host approval")).toBeVisible();
      expect(await status(observer, statePath)).toBe(403);
    }

    expect(await status(player, requestsPath)).toBe(403);
    await openGameMenu(player);
    await expect(player.getByText("Spectator requests", { exact: true })).toHaveCount(0);
    await openGameMenu(host);
    await host.getByText("Spectator requests", { exact: true }).click();
    const queue = host.getByRole("list", { name: "Spectator requests" });
    const allowedRequest = queue.getByRole("listitem").filter({ hasText: "Approved observer" });
    const rejectedRequest = queue.getByRole("listitem").filter({ hasText: "Declined observer" });
    await allowedRequest.getByRole("button", { name: "Approve", exact: true }).click();
    await rejectedRequest.getByRole("button", { name: "Decline", exact: true }).click();
    await expect(gameRow(declined).getByText("Spectator request declined")).toBeVisible();
    await expect(gameRow(declined).getByRole("button", { name: "Watch game", exact: true })).toHaveCount(0);
    expect(await status(declined, statePath)).toBe(403);

    await gameRow(approved).getByRole("button", { name: "Watch game", exact: true }).click();
    await expect(approved.getByTestId("watch-mode")).toBeVisible();
    await expect(approved.getByRole("button", { name: "Browse your library", exact: true })).toHaveCount(0);
    const packet = await projectedPacket(approved);
    expect(packet.principal).toBe("spectator");
    expect(packet.decision).toBe(null);
    expect(JSON.stringify(packet)).not.toMatch(/"cap"|"hand"|"known_top"/);

    await allowedRequest.getByRole("button", { name: "Revoke access", exact: true }).click();
    await expect(approved.getByRole("alert")).toContainText("no longer has access", { timeout: 6_000 });
    await expect(approved.locator(".game-shell")).toHaveCount(0);
    expect(await status(approved, statePath)).toBe(403);
    await approved.getByRole("button", { name: "Return to lobby" }).click();
    await approved.goto("/#/public");
    await expect(gameRow(approved).getByText("Spectator access revoked")).toBeVisible();
    expect(commands).toEqual([]);
  } finally {
    await Promise.all([...contexts, ...viewers].map((context) => context.close()));
  }
});
