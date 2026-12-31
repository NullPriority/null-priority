import { expect, test } from "@playwright/test";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

test.describe("@interaction-live casting during cascade resolution", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(300_000);
  test.use({ actionTimeout: 20_000 });

  test("recover the caster's offer and cast Sol Ring once above the original spell", async ({ browser }) => {
    await withGame(browser, "resolution", async ({ pages, spectator, gameId }) => {
      const { A, B, C, D } = pages;
      const offer = A.getByTestId("exile-cast-choice");
      await expect(offer).toBeVisible();
      const { decision } = await projectedPacket(A);
      expect(decision.kind).toBe("selection.exile_cast");
      for (const viewer of [B, C, D, spectator]) {
        expect((await projectedPacket(viewer)).decision ?? null).toBeNull();
        await expect(viewer.getByTestId("exile-cast-choice")).toHaveCount(0);
      }

      await A.reload();
      await expect(offer.getByTestId("action-decline")).toBeEnabled();
      expect((await projectedPacket(A)).decision.id).toBe(decision.id);
      const command = await submitOnce(A, () => offer.getByTestId("action-cast").press("Enter"), true);
      expect(command.action_id).toBe("cast");
      await expect(offer).toBeHidden();

      for (const viewer of [A, spectator]) {
        await viewer.reload();
        await expect(viewer.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
        const { state } = await projectedPacket(viewer);
        expect(state.stack).toMatchObject([
          { kind: "spell", label: expect.stringContaining("Sol Ring") },
          { kind: "spell", label: expect.stringContaining("Maelstrom Colossus") },
        ]);
        const events = await publicEvents(viewer, gameId);
        expect(events.filter(event => event.code === "cascade.resolve")).toHaveLength(1);
      }
    });
  });
});
