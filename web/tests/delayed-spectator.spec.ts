import { expect, test, type Page } from "@playwright/test";
import { clickMove, projectedPacket } from "./support/playtest.ts";
import { startRoomGame } from "./support/startup.ts";
import { disableAutoPass, enter as enterGuest, submitPrivateDeck } from "./support/tableAuth.ts";

async function enter(page: Page, name: string, route = "/") {
  await enterGuest(page, name, { route });
  await disableAutoPass(page);
}

async function deck(page: Page, commander: string, land: string) {
  await submitPrivateDeck(page, "Spectator delay fixture", commander, land);
}

test("@browser-lifecycle public spectators receive the current read-only game", async ({ browser }) => {
  test.setTimeout(150_000);
  const contexts = await Promise.all(Array.from({ length: 3 }, () => browser.newContext({
    viewport: { width: 1440, height: 820 },
  })));
  try {
    for (const context of contexts) await context.route("**/api/v1/cards/*/image?*", (request) => request.abort());
    const [host, pilot, viewer] = await Promise.all(contexts.map((context) => context.newPage()));
    await Promise.all([
      enter(host, "Delayed host"), enter(pilot, "Delayed pilot"), enter(viewer, "Delayed viewer", "/#/public"),
    ]);
    await host.getByTestId("room-size").selectOption("2");
    await host.getByLabel("Table visibility").selectOption("public");
    await host.getByTestId("create-room").click();
    const invite = await host.getByTestId("room-invite").textContent();
    expect(invite).toBeTruthy();
    await expect(host.getByText("Public spectator delay", { exact: true })).toHaveCount(0);
    await pilot.getByTestId("invite-code").fill(invite!);
    await pilot.getByTestId("seat-select").selectOption("B");
    await pilot.getByTestId("join-room").click();
    await Promise.all([deck(host, "Yargle and Multani", "Swamp"), deck(pilot, "Adeline, Resplendent Cathar", "Plains")]);
    await startRoomGame(host);
    const gameId = (await host.locator(".game-shell").getAttribute("data-game-id"))!;
    await viewer.reload();
    await viewer.locator(`li[data-game-id="${gameId}"]`).getByRole("button", { name: "Watch game", exact: true }).click();
    await expect(viewer.getByTestId("watch-mode")).toBeVisible();
    await expect(viewer.getByTestId("spectator-delay-indicator")).toHaveCount(0);
    const initial = await projectedPacket(viewer);
    expect(initial.decision).toBeNull();

    for (const page of [host, pilot]) await clickMove(page, page.getByTestId("action-keep"));
    const live = await projectedPacket(host);
    await expect.poll(() => projectedPacket(viewer).then((view) => view.state.turn.seq)).toBe(live.state.turn.seq);
    expect((await projectedPacket(viewer)).decision).toBeNull();
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});
