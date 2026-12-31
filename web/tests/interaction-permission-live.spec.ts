import { expect, test } from "@playwright/test";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

test.describe("@interaction-live temporary play permission", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(300_000);
  test.use({ actionTimeout: 20_000 });

  test("recover both impulse offers and play only the exiled land once", async ({ browser }) => {
    await withGame(browser, "permission", async ({ pages: { A, B, C, D }, spectator, gameId }) => {
      const land = '[data-zone-offer][data-card-ref="A91"]';
      const play = { id: "play-land:A91", from: "exile", card: "A91" };
      const cast = { id: "cast:A92", from: "exile", card: "A92" };
      for (const viewer of [B, C, D, spectator]) {
        const { state, decision } = await projectedPacket(viewer);
        expect(state.players.A.ex).toEqual(expect.arrayContaining([
          expect.objectContaining({ id: "A91", n: "Island" }),
          expect.objectContaining({ id: "A92", n: "Panharmonicon" }),
        ]));
        expect(decision ?? null).toBeNull();
        await expect(viewer.locator(land)).toHaveCount(0);
      }

      await expect(A.locator(land).first()).toBeVisible();
      const { decision } = await projectedPacket(A);
      expect(decision.legal_actions).toContainEqual(expect.objectContaining(play));
      expect(decision.legal_actions).toContainEqual(expect.objectContaining(cast));
      await A.reload();
      await expect(A.locator(land).first()).toBeVisible();
      expect((await projectedPacket(A)).decision.id).toBe(decision.id);
      const command = await submitOnce(A, () => A.locator(land).first().press("Enter"), true);
      expect(command.action_id).toBe(play.id);

      for (const viewer of [A, spectator]) {
        await viewer.reload();
        await expect(viewer.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
        const packet = await projectedPacket(viewer);
        expect(packet.state.players.A.bf).toContainEqual(expect.objectContaining({ id: "A91" }));
        expect(packet.state.players.A.ex).toMatchObject([{ id: "A92" }]);
        if (viewer === A) {
          expect(packet.decision.legal_actions).not.toContainEqual(expect.objectContaining(play));
          expect(packet.decision.legal_actions).toContainEqual(expect.objectContaining(cast));
        }
        expect((await publicEvents(viewer, gameId)).filter(event => event.code === "land.play")).toHaveLength(1);
      }
    });
  });
});
