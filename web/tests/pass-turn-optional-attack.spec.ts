import { expect, test } from "@playwright/test";
import { boardCard, castOffer, clickMove, driveTo, startPlaytestPod } from "./support/playtest.ts";
import { driveUntil } from "./support/progress.ts";
import { completeCastGesture } from "./support/startup.ts";

test("@browser-rules Pass Turn ends a turn with an eligible attacker uncommitted", async ({ browser }, info) => {
  test.setTimeout(220_000);
  const plain = { commander: "Yargle and Multani", cards: "99 Swamp" };
  const { contexts, pages } = await startPlaytestPod(browser, [
    plain, { commander: "Mishra, Eminent One", cards: "1 Raging Goblin\n98 Mountain" }, plain, plain,
  ], 2064);
  const [, attacker] = pages;
  const otherPilots = pages.filter((page) => page !== attacker);
  try {
    const land = attacker.getByTestId("decision-panel").locator('[data-testid^="action-play-land:"]').first();
    await driveTo(pages, land, info, "Reach the attacking seat's precombat main phase");
    const autoPass = attacker.getByTestId("auto-pass-toggle");
    if (await autoPass.getAttribute("aria-pressed") === "true") await autoPass.click();
    await expect(autoPass).toHaveAttribute("aria-pressed", "false");
    await clickMove(attacker, land);
    const cast = castOffer(attacker, "Raging Goblin");
    await driveTo(pages, cast, info, "Offer the hasty creature");
    await completeCastGesture(attacker, () => cast.click());
    const goblin = boardCard(attacker, "Raging Goblin");
    await driveTo(pages, goblin, info, "Resolve the hasty creature before yielding");
    await expect(goblin).toHaveAttribute("data-tapped", "false");
    await expect(attacker.locator(".game-shell")).toHaveAttribute("data-phase", "precombat_main");

    const attackRequests: string[] = [];
    attacker.on("request", (request) => {
      if (request.method() !== "POST" || !request.url().endsWith("/commands")) return;
      const command = request.postDataJSON();
      if (command.action_id === "attack") attackRequests.push(JSON.stringify(command.choices?.attackers));
    });
    await attacker.getByTestId("table-bottom-dock").getByRole("button", { name: "Pass turn", exact: true }).click();
    await driveUntil(otherPilots, async () => {
      return (await attacker.getByTestId("active-turn-label").textContent())?.includes("Seat C") ?? false;
    }, info, {
      label: "Only Pass Turn should drive the attacking player through optional attackers",
      overallMs: 45_000,
      noProgressMs: 15_000,
    });
    expect(attackRequests).toEqual(["{}"]);
    await expect(goblin).toHaveAttribute("data-tapped", "false");
    await expect(otherPilots[0].getByTestId("player-A").getByLabel("40 life")).toBeVisible();
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});
