import { expect, test, type Page } from "@playwright/test";
import { clickMove, projectedPacket, startRulesPod } from "./support/playtest.ts";

async function stopOnTargets(page: Page) {
  const toggle = page.locator("[data-priority-stops]");
  await toggle.press("Enter");
  const panel = page.locator(".priority-controls-panel");
  await expect(panel.getByText("No phase stops set.")).toBeVisible();
  await panel.getByRole("checkbox", { name: "Target my creatures", exact: true }).check();
  await expect(panel.getByText("Syncing priority stops…")).toHaveCount(0);
  await toggle.press("Enter");
}

test("@browser-rules @T26 a target stop leaves both players their first main phase", async ({ browser }) => {
  test.setTimeout(150_000);
  const { contexts, pages: [a, b] } = await startRulesPod(browser, [
    { commander: "Yargle and Multani", cards: "1 Sol Ring\n98 Swamp" },
    { commander: "Isamaru, Hound of Konda", cards: "99 Plains" },
  ], 323, { width: 1366, height: 768 }, undefined, undefined, undefined, ["/tabletop", "/tabletop"]);
  const land = (page: Page) => page.getByTestId("tabletop-hand")
    .locator("button[data-playable]").and(page.getByRole("button", { name: /^(Swamp|Plains), [AB] · Hand/ })).first();
  try {
    await expect(a.getByTestId("priority-label")).toHaveText("Manual main priority");
    await stopOnTargets(b);
    await clickMove(a, land(a));
    await stopOnTargets(a);
    // Enabling a response stop cannot authorize skipping an available cast.
    const endTurn = a.getByRole("button", { name: "End turn", exact: true });
    await expect(endTurn).toBeEnabled();
    const first = await projectedPacket(a);
    expect(first.state.turn).toMatchObject({ active: "A", phase: "precombat_main", priority: "A" });
    expect(first.decision.legal_actions).toContainEqual(expect.objectContaining({ action: "cast" }));
    await endTurn.click();

    // B started seeking the event on A's turn. It must expire before B's land offer.
    await expect(b.getByTestId("priority-label")).toHaveText("Manual main priority", { timeout: 45_000 });
    const next = await projectedPacket(b);
    expect(next.state.turn).toMatchObject({ active: "B", phase: "precombat_main", priority: "B" });
    expect(next.decision.legal_actions).toContainEqual(expect.objectContaining({ action: "play_land" }));
    await clickMove(b, land(b));
    await expect(b.getByTestId("action-pass")).toBeEnabled();
    const afterLand = await projectedPacket(b);
    expect(afterLand.state.turn).toMatchObject({ active: "B", phase: "precombat_main", priority: "B" });
    expect(afterLand.decision.legal_actions).toContainEqual(expect.objectContaining({ action: "cast" }));
    await b.locator("[data-priority-stops]").press("Enter");
    await expect(b.getByRole("checkbox", { name: "Target my creatures", exact: true })).toBeChecked();
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});
