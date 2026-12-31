import { expect, test } from "@playwright/test";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

test("@interaction-live Zirda moves to hand once even with mana for a second payment", async ({ browser }) => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(240_000);
  await withGame(browser, "companion", async ({ pages: { A, B, C, D }, spectator, gameId }) => {
    const before = await projectedPacket(A);
    const companion = { action: "companion_to_hand" };
    const offer = before.decision.legal_actions.find((row: { action: string }) => row.action === companion.action);
    expect(offer).toMatchObject({ ...companion, seat: "A", requirements: { GENERIC: 3 } });
    expect(before.state.players.A.mana.C).toBe(6);
    const button = A.getByTestId("action-" + offer.id);
    await expect(button).toBeEnabled();
    for (const observer of [B, C, D, spectator]) {
      await expect(observer.getByTestId("action-" + offer.id)).toHaveCount(0);
      expect((await projectedPacket(observer)).decision).toBeNull();
    }

    const command = await submitOnce(A, () => button.press("Enter"), true);
    expect(command.action_id).toBe(offer.id);
    await A.reload();
    await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
    await expect(A.getByTestId("action-pass")).toBeEnabled();
    await expect(button).toHaveCount(0);
    const after = await projectedPacket(A);
    expect(after.decision.legal_actions).not.toContainEqual(expect.objectContaining(companion));
    expect(after.state.players.A.mana.C).toBe(3);
    expect(after.state.players.A.hand).toHaveLength(before.state.players.A.hand_n + 1);
    expect(after.state.players.A.hand).toContainEqual(expect.objectContaining({
      id: offer.card, n: "Zirda, the Dawnwaker",
    }));
    for (const observer of [B, spectator]) {
      const owner = (await projectedPacket(observer)).state.players.A;
      expect(owner.hand_n).toBe(after.state.players.A.hand.length);
      expect(owner.hand).toBeUndefined();
    }
    const events = await publicEvents(spectator, gameId);
    expect(events.filter(row => row.code === "companion.to_hand")).toHaveLength(1);
  });
});
