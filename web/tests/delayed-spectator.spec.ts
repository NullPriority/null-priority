import { expect, test, type Page } from "@playwright/test";
import { clickMove, projectedPacket } from "./support/playtest";
import { startRoomGame } from "./support/startup";

async function enter(page: Page, name: string, route = "/") {
  await page.goto(route);
  await page.getByTestId("display-name").fill(name);
  await page.getByTestId("create-guest").click();
  await expect(page.getByRole("heading", { name: "Find your table" })).toBeVisible();
  await page.evaluate(async () => {
    const module = "/src/api.ts";
    const { api } = await import(module);
    const { guest_id: guest } = await api.tableSettings();
    await api.updateTableSettings(guest, { preferences: { autoPass: false } });
  });
}

async function deck(page: Page, commander: string, land: string) {
  await page.getByTestId("deck-paste-toggle").click();
  await page.getByTestId("deck-name").fill("Spectator delay fixture");
  await page.getByTestId("commander-name").fill(commander);
  await page.getByTestId("deck-list").fill("Commander:\n1 " + commander + "\n\nMainboard:\n99 " + land);
  await page.getByTestId("submit-deck").click();
  await page.getByRole("button", { name: "Save as private", exact: true }).click();
  await expect(page.getByRole("button", { name: "Change deck", exact: true })).toBeVisible();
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
