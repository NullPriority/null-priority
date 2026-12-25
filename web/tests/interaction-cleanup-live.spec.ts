import { expect, test } from "@playwright/test";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

test.describe("@interaction-live cleanup discard", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated server with native scenes");
  test.setTimeout(220_000);
  test.use({ actionTimeout: 20_000 });

  test("discard exactly two cards from nine without revealing the remaining seven", async ({ browser }) => {
    await withGame(browser, "cleanup", async ({ pages: { A, B, C, D }, spectator, gameId }) => {
      const before = await projectedPacket(A);
      expect(before.decision).toMatchObject({ kind: "cleanup.discard", actor: "A", ctx: { count: 2 } });
      const hand: { id: string; n: string }[] = before.state.players.A.hand;
      expect(hand).toHaveLength(9);
      const plains = hand.find(card => card.n === "Plains")!.id;
      const discard = ["A92", plains];
      const kept = hand.map(card => card.id).filter(id => !discard.includes(id));
      expect(kept).toContain("A91");

      await A.reload();
      await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      expect((await projectedPacket(A)).decision.id).toBe(before.decision.id);
      const dock = A.locator("[data-meridian-hand-choice]");
      const confirm = dock.getByTestId("submit-choice");
      await expect(dock).toContainText("0/2");
      await expect(confirm).toBeDisabled();
      await A.locator('[data-fan-entry="A92"]').press("Enter");
      await expect(dock).toContainText("1/2");
      await expect(confirm).toBeDisabled();
      await A.locator(`[data-fan-entry="${plains}"]`).press("Enter");
      await expect(dock).toContainText("2/2");
      for (const viewer of [B, C, D, spectator]) {
        const packet = await projectedPacket(viewer);
        expect(packet.decision ?? null).toBeNull();
        expect(packet.state.players.A.hand_n).toBe(9);
        expect(packet.state.players.A.hand).toBeUndefined();
        expect(JSON.stringify(packet)).not.toMatch(/"A9[12]"|Force of Will|"Opt"/);
        await expect(viewer.locator("[data-meridian-hand-choice]")).toHaveCount(0);
      }
      const sent = await submitOnce(A, () => confirm.press("Enter"), true);
      expect(sent).toMatchObject({ action_id: "discard", choices: { cards: discard } });
      await A.reload();
      await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      await expect(dock).toHaveCount(0);
      for (const viewer of [A, B, C, D, spectator]) {
        await expect.poll(async () => (await projectedPacket(viewer)).state.players.A.hand_n).toBe(7);
        const packet = await projectedPacket(viewer);
        const owner = packet.state.players.A;
        expect(owner.gy).toMatchObject([{ id: "A92", n: "Opt" }, { id: plains, n: "Plains" }]);
        if (viewer === A) {
          expect(owner.hand.map((card: { id: string }) => card.id).sort()).toEqual(kept.slice().sort());
        } else {
          expect(owner.hand).toBeUndefined();
          expect(JSON.stringify(packet)).not.toMatch(/"A91"|Force of Will/);
        }
      }
      const events = await publicEvents(spectator, gameId);
      expect(events.filter(row => row.code === "cleanup.discard")).toHaveLength(1);
      expect(JSON.stringify(events)).not.toMatch(/"A91"|Force of Will/);
    });
  });
});
