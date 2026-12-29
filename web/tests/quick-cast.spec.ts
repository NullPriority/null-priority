import { expect, test } from "@playwright/test";
import { castOffer, clickMove, driveTo, projectedPacket, startPlaytestPod } from "./support/playtest.ts";

test("@browser-rules @quick-play a human casts a sole-target counterspell directly with normal automatic payment", async ({ browser }, info) => {
  test.setTimeout(300_000);
  const { contexts, pages } = await startPlaytestPod(browser, [
    { commander: "Yargle and Multani", cards: "1 Sol Ring\n98 Swamp" },
    { commander: "Mishra, Eminent One", cards: "1 An Offer You Can't Refuse\n98 Island" },
  ], 323);
  const [caster, responder] = pages;
  try {
    for (const page of pages) {
      const land = page.getByTestId("decision-panel").locator('[data-testid^="action-play-land:"]').first();
      await driveTo(pages, land, info, "Play a mana source");
      await clickMove(page, land);
    }
    await responder.getByTestId("auto-pass-toggle").click();
    const ring = castOffer(caster, "Sol Ring");
    await driveTo(pages, ring, info, "Offer Sol Ring");
    await clickMove(caster, ring);
    const spell = castOffer(responder, "An Offer You Can't Refuse");
    await driveTo(pages, spell, info, "Offer the counterspell");
    const packet = await projectedPacket(responder);
    const offer = packet.decision.legal_actions.find((a: { action: string }) => a.action === "cast");
    const [group] = offer.target_schema.groups;
    expect(group).toMatchObject({ min: 1, max: 1, legal_refs: [packet.state.stack[0].id] });
    const moves: unknown[] = [];
    responder.on("request", request => {
      if (!request.url().endsWith("/commands") || request.method() !== "POST") return;
      const { action_id, decision_id, choices } = request.postDataJSON();
      if (action_id === offer.id) moves.push({ action_id, decision_id, choices });
    });
    await expect(spell).toBeVisible();
    expect(moves).toHaveLength(0);
    await clickMove(responder, spell);
    await expect(responder.getByTestId("public-action-draft")).toHaveCount(0);
    await expect(responder.getByTestId("choice-dialog")).toHaveCount(0);
    await expect(responder.getByTestId("stack-panel")).toContainText("An Offer You Can't Refuse");
    expect(moves).toEqual([{ action_id: offer.id, decision_id: packet.decision.id,
      choices: { cost_option: "normal", targets: { [group.id]: group.legal_refs } } }]);
  } finally {
    await Promise.all(contexts.map(context => context.close()));
  }
});
