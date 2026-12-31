import { expect, test } from "@playwright/test";
import { submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

test.describe("@interaction-live simultaneous attack triggers", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated server with native scenes");
  test.setTimeout(240_000);
  test.use({ actionTimeout: 20_000 });

  test("keyboard ordering puts the draw before the win check on every screen", async ({ browser }) => {
    await withGame(browser, "trigger", async ({ pages, spectator, gameId }) => {
      const { A, B, C, D } = pages;
      const { decision, state } = await projectedPacket(A);
      expect(decision).toMatchObject({ kind: "trigger.order", actor: "A" });
      const [growth, win] = decision.ctx.triggers;
      expect(growth.label).toContain("draw a card");
      expect(win.label).toContain("you win the game");
      for (const viewer of [B, C, D, spectator]) {
        expect((await projectedPacket(viewer)).decision ?? null).toBeNull();
        await expect(viewer.locator(".trigger-order-cards")).toHaveCount(0);
      }

      await A.reload();
      await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      expect((await projectedPacket(A)).decision.id).toBe(decision.id);
      const form = A.getByTestId("contextual-decision");
      const rows = form.locator(".trigger-order-cards li");
      await expect(rows).toHaveCount(2);
      await expect(rows.first()).toContainText("you win the game");
      await form.getByRole("button", { name: "Move trigger 2 earlier in resolution" }).press("Enter");
      await expect(rows.first()).toContainText("Resolves first");
      await expect(rows.first()).toContainText("draw a card");
      await expect(rows.last()).toContainText("you win the game");
      const command = await submitOnce(A, () => form.getByTestId("submit-choice").press("Enter"), true);
      // The command lists stack placement order. The public stack lists resolution order.
      expect(command.action_id).toBe("order");
      expect(command.choices).toEqual({ triggers: [win.id, growth.id] });
      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      const viewers = [A, B, C, D, spectator];
      for (const viewer of viewers) {
        expect((await projectedPacket(viewer)).state.stack).toMatchObject([{ id: growth.id }, { id: win.id }]);
      }
      for (const pilot of [A, B, C, D]) {
        const pass = pilot.getByTestId("action-pass");
        await expect(pass).toBeEnabled();
        await submitOnce(pilot, () => pass.press("Enter"));
      }
      for (const viewer of viewers) {
        const after = await projectedPacket(viewer);
        expect(after.state.stack).toMatchObject([{ id: win.id }]);
        expect(after.state.players.A.hand_n).toBe(state.players.A.hand_n + 1);
      }
    });
  });
});
