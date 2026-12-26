import { expect, test } from "@playwright/test";
import { clickMove, driveTo, startPlaytestPod } from "./support/playtest.ts";
import { openGameMenu } from "./support/startup.ts";

test("@browser-lifecycle publishes a completed match with only player-approved deck links", async ({ browser }, info) => {
  test.setTimeout(210_000);
  const commander = "Yargle and Multani";
  const deck = { commander, cards: "99 Swamp" };
  const { contexts, pages: [host, player] } = await startPlaytestPod(browser, [deck, deck], 30833, undefined, undefined,
    (page) => page.route("**/api/v1/cards/*/image?*", (route) => route.abort()));
  const outside = await browser.newContext();
  contexts.push(outside);
  try {
    const viewer = await outside.newPage();
    const gameId = await host.locator(".game-shell").getAttribute("data-game-id");
    expect(gameId).toBeTruthy();
    const recapRoute = `/#/recap/${gameId}`;
    await viewer.goto(recapRoute);
    await viewer.getByTestId("display-name").fill("Recap reader");
    await viewer.getByTestId("create-guest").click();
    await expect(viewer.getByRole("alert")).toContainText("unavailable for this match");

    const { id: approvedDeck } = await player.evaluate(async (name) => {
      const moduleName = "/src/api.ts";
      const { api } = await import(moduleName);
      return (await api.saveDeckDraft({ name: "Swamp primer", public: true, entries: [
        { name, quantity: 1, board: "commander" },
        { name: "Swamp", quantity: 99, board: "mainboard" },
      ] })).deck;
    }, commander);
    await driveTo([host, player], host.getByTestId("action-pass"), info, "Reach a priority window");
    await openGameMenu(host);
    await host.getByTestId("action-concede").click();
    await clickMove(host, host.getByTestId("choice-dialog").getByTestId("submit-choice"));
    await expect(player.getByTestId("game-over-banner")).toContainText("Seat B wins");

    await openGameMenu(player);
    await player.getByText("Postgame recap", { exact: true }).click();
    await expect(player.getByRole("button", { name: "Publish public recap" })).toHaveCount(0);
    await player.getByLabel("Deck to link").selectOption(approvedDeck);
    await player.getByRole("button", { name: "Link my deck" }).click();
    await expect(player.getByRole("button", { name: "Remove my deck link" })).toBeVisible();
    await openGameMenu(host);
    await host.getByText("Postgame recap", { exact: true }).click();
    await host.getByRole("button", { name: "Publish public recap" }).click();
    await expect(host.getByRole("button", { name: "Unpublish recap" })).toBeVisible();
    await viewer.reload();
    await expect(viewer.getByRole("heading", { name: "Commander duel recap" })).toBeVisible();
    await expect(viewer.getByText("Seat B won", { exact: true })).toBeVisible();
    await expect(viewer.getByRole("link", { name: "Swamp primer" })).toHaveAttribute("href", `#/decks/${approvedDeck}`);
    await expect(viewer.getByTestId("own-hand")).toHaveCount(0);

    await player.getByRole("button", { name: "Remove my deck link" }).click();
    await expect(player.getByRole("button", { name: "Remove my deck link" })).toHaveCount(0);
    await viewer.reload();
    await expect(viewer.getByText("Seat B won", { exact: true })).toBeVisible();
    await expect(viewer.getByRole("link", { name: "Swamp primer" })).toHaveCount(0);
    await host.getByRole("button", { name: "Unpublish recap" }).click();
    await expect(host.getByRole("button", { name: "Publish public recap" })).toBeVisible();
    await viewer.reload();
    await expect(viewer.getByRole("alert")).toContainText("isn’t published");
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});
