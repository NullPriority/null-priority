import { expect, test, type Page } from "@playwright/test";
import { driveTo, projectedState, startRulesPod, pressMove } from "./support/playtest.ts";
import { driveUntil } from "./support/progress.ts";

test("@browser-rules @T33 pays an actual Norn's Annex attack cost through Meridian", async ({ browser }, info) => {
  test.setTimeout(210_000);
  const pod = await startRulesPod(browser, [
    { commander: "Chulane, Teller of Tales", cards: "92 Plains\n1 Norn's Annex\n6 Plains" },
    { commander: "Mishra, Eminent One", cards: "11 Mountain\n1 Raging Goblin\n87 Mountain" },
  ], 70156, { width: 1366, height: 768 }, undefined, undefined, undefined, ["/tabletop", "/tabletop"]);
  const [defender, attacker] = pod.pages;
  const costs: unknown[] = [];
  attacker.on("request", request => {
    if (!request.url().endsWith("/commands") || request.method() !== "POST") return;
    const move = request.postDataJSON();
    if (move.action_id === "attack") costs.push(move.choices);
  });
  const offer = (page: Page, card: string) => page.getByTestId("tabletop-hand").locator("button[data-playable]")
    .and(page.getByRole("button", { name: new RegExp("^" + card + ", [AB] · Hand") })).first();
  try {
    // Spend the earlier land drops on both sides so the creature does not
    // have to be discarded to hand size before the Annex resolves.
    for (let index = 0; index < 3; index++) {
      const plains = offer(defender, "Plains");
      await driveTo(pod.pages, plains, info, "Reach Plains " + (index + 1));
      await pressMove(defender, plains);
      if (index < 2) {
        const mountain = offer(attacker, "Mountain");
        await driveTo(pod.pages, mountain, info, "Reach Mountain " + (index + 1));
        await pressMove(attacker, mountain);
      }
    }
    const annex = offer(defender, "Norn's Annex");
    await driveTo(pod.pages, annex, info, "Reach Norn's Annex with three mana");
    await annex.press("Enter");
    const cast = defender.getByTestId("choice-dialog").getByTestId("submit-choice");
    const stack = defender.getByTestId("stack-panel").getByText("Norn's Annex", { exact: true });
    await expect(cast.or(stack).first()).toBeVisible();
    if (await cast.isVisible()) await pressMove(defender, cast);
    await driveUntil(pod.pages, async () => (await projectedState(defender)).players.A.bf
      .some((card: { n: string }) => card.n === "Norn's Annex"), info,
    {label: "Resolve Norn's Annex", noProgressMs: 12_000, overallMs: 55_000});

    const mountain = offer(attacker, "Mountain");
    await driveTo(pod.pages, mountain, info, "Reach the attacking player's Mountain");
    await pressMove(attacker, mountain);
    const goblin = offer(attacker, "Raging Goblin");
    await driveTo(pod.pages, goblin, info, "Reach Raging Goblin");
    await pressMove(attacker, goblin);
    const form = attacker.getByRole("form", { name: "Declare attackers", exact: true });
    const choice = form.getByTestId("submit-choice");
    // Confirmation is disabled until a creature has been selected.
    await driveTo(pod.pages, form, info, "Reach the taxed attack declaration");
    await expect(choice).toBeDisabled();
    const body = attacker.getByTestId("own-battlefield").getByRole("button", { name: /^Inspect Raging Goblin/ });
    const ref = await body.getAttribute("data-card-ref");
    await body.press("Enter");
    await attacker.getByTestId("player-A").getByRole("button", { name: /^Seat A,/ }).press("Enter");
    const payment = form.getByRole("combobox", { name: /Norn's Annex/ });
    await expect(payment.getByRole("option", { name: "Pay 2 life" })).toHaveCount(1);
    await choice.press("Enter");
    await expect(form.getByRole("alert")).toContainText("Choose mana or life");
    expect(costs).toHaveLength(0);
    const before = (await projectedState(attacker)).players.B.life;
    await payment.selectOption("life");
    expect(costs).toHaveLength(0);
    await pressMove(attacker, choice);
    await expect.poll(async () => (await projectedState(attacker)).players.B.life).toBe(before - 2);
    expect(costs).toHaveLength(1);
    expect(costs[0]).toMatchObject({ attackers: { [ref!]: "A" } });
    const paid = costs[0] as { phyrexian_payments: Record<string, string> };
    expect(Object.values(paid.phyrexian_payments)).toEqual(["life"]);
  } finally {
    await Promise.all(pod.contexts.map(context => context.close()));
  }
});
