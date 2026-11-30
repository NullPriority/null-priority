import { expect, test } from "@playwright/test";
import { projectedPacket, startPlaytestPod } from "./support/playtest";
import { openGameMenu } from "./support/startup";

test("@browser-lifecycle only the selected seat can share its hand and submitted deck independently", async ({ browser }) => {
  test.setTimeout(150_000);
  const { contexts, pages: [host, player] } = await startPlaytestPod(browser, [
    { commander: "Yargle and Multani", cards: "99 Swamp" },
    { commander: "Adeline, Resplendent Cathar", cards: "99 Plains" },
  ], 78189, { width: 1440, height: 820 }, undefined, undefined, async (owner) => {
    await owner.getByLabel("Table visibility").selectOption("invite");
    await owner.evaluate(async () => {
      const module = "/src/api.ts";
      const { api } = await import(module);
      const { guest_id: guest } = await api.tableSettings();
      await api.updateTableSettings(guest, { preferences: { autoPass: false } });
    });
  });
  const observerContext = await browser.newContext();
  try {
    const observer = await observerContext.newPage();
    const gameId = (await host.locator(".game-shell").getAttribute("data-game-id"))!;
    const gameRow = observer.locator("li[data-game-id=" + JSON.stringify(gameId) + "]");
    let gameCommands = 0;
    observer.on("request", (request) => {
      if (request.method() === "POST" && new URL(request.url()).pathname.endsWith("/commands")) gameCommands += 1;
    });
    await observer.goto("/#/public");
    await observer.getByTestId("display-name").fill("Sharing observer");
    await observer.getByTestId("create-guest").click();
    await gameRow.getByRole("button", { name: "Request to watch", exact: true }).click();
    await openGameMenu(host);
    await host.getByText("Spectator requests", { exact: true }).click();
    await host.getByRole("list", { name: "Spectator requests" }).getByRole("button", { name: "Approve", exact: true }).click();
    await gameRow.getByRole("button", { name: "Watch game", exact: true }).click();
    await expect(observer.getByTestId("watch-mode")).toBeVisible();

    await openGameMenu(observer);
    await observer.getByText("Shared hand and deck", { exact: true }).click();
    const seats = observer.getByRole("list", { name: "Seats available for sharing" });
    const seatB = seats.getByRole("listitem").filter({ hasText: "Seat B" });
    await seatB.getByRole("button", { name: "Request hand" }).click();
    await seatB.getByRole("button", { name: "Request deck" }).click();
    await expect(seatB.getByText("hand request pending")).toBeVisible();
    await expect(seatB.getByText("deck request pending")).toBeVisible();

    await host.getByText("Card sharing requests", { exact: true }).click();
    await expect(host.getByText("No card sharing requests.")).toBeVisible();
    await openGameMenu(player);
    await player.getByText("Card sharing requests", { exact: true }).click();
    const playerRequests = player.getByRole("list", { name: "Card sharing requests" });
    await playerRequests.getByRole("button", { name: "Approve hand", exact: true }).click();
    await seatB.getByRole("button", { name: "View hand", exact: true }).click();
    const hand = observer.getByRole("region", { name: "Seat B shared hand" });
    await expect(hand.getByText("7 × Plains", { exact: true })).toBeVisible();
    await hand.getByRole("button", { name: "Refresh hand" }).click();
    await expect(seatB.getByText("deck request pending")).toBeVisible();
    await expect(seatB.getByRole("button", { name: "View deck" })).toHaveCount(0);
    const publicPacket = await projectedPacket(observer);
    expect(publicPacket.principal).toBe("spectator");
    expect(publicPacket.decision).toBe(null);
    expect(JSON.stringify(publicPacket)).not.toMatch(/"cap"|"hand"|"known_top"/);

    await playerRequests.getByRole("button", { name: "Approve deck", exact: true }).click();
    await playerRequests.getByRole("button", { name: "Revoke hand", exact: true }).click();
    await expect(hand).toHaveCount(0);
    await expect(seatB.getByText("hand access revoked")).toBeVisible();
    await seatB.getByRole("button", { name: "View deck", exact: true }).click();
    const deck = observer.getByRole("region", { name: "Seat B shared deck" });
    await expect(deck.getByText("Playtest deck B", { exact: true })).toBeVisible();
    await expect(deck.getByRole("heading", { name: "Main deck · 99" })).toBeVisible();
    await expect(deck.getByText("Playtest deck A", { exact: true })).toHaveCount(0);
    await playerRequests.getByRole("button", { name: "Revoke deck", exact: true }).click();
    await expect(deck).toHaveCount(0);
    await expect(seatB.getByText("deck access revoked")).toBeVisible();
    expect(gameCommands).toBe(0);
  } finally {
    await Promise.all([...contexts, observerContext].map((context) => context.close()));
  }
});
