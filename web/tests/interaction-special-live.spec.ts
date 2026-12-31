import { expect, test } from "@playwright/test";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

test.describe("@interaction-live F31 special actions", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.use({ actionTimeout: 15_000 });
  test.setTimeout(240_000);

  test("foretell spends two once, keeps priority and conceals the face across reload", async ({ browser }) => {
    await withGame(browser, "special", async ({ pages: { A, B, C, D }, spectator, gameId }) => {
      const name = "Alrund's Epiphany";
      const before = await projectedPacket(A);
      const action = before.decision.legal_actions.find((row: { action: string }) =>
        row.action === "stage_cast_lifecycle");
      expect(action).toMatchObject({ card: "A91", label: "Foretell " + name, lifecycle: { kind: "foretell" } });
      expect(before.state.players.A.mana).toEqual({ C: 2 });
      const others = [B, C, D, spectator];
      for (const viewer of others) {
        const packet = await projectedPacket(viewer);
        expect(packet.decision ?? null).toBeNull();
        expect(JSON.stringify(packet)).not.toContain(name);
        await expect(viewer.locator('[data-fan-entry="A91"]')).toHaveCount(0);
      }

      const command = await submitOnce(A, async () => {
        await A.locator('[data-fan-entry="A91"]').press("Enter");
        if (action.form) await A.getByTestId("submit-choice").press("Enter");
      }, true);
      expect(command.action_id).toBe(action.id);
      await Promise.all([A, spectator].map(async viewer => {
        await viewer.reload();
        await expect(viewer.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      }));
      const owner = await projectedPacket(A);
      expect(owner.decision).toMatchObject({ kind: "priority", actor: "A" });
      expect(owner.state.stack).toEqual([]);
      expect(owner.state.players.A.mana).toEqual({});
      expect(owner.state.players.A.hand_n).toBe(before.state.players.A.hand_n - 1);
      expect(owner.state.players.A.ex).toMatchObject([{ id: "A91", n: name, fd: 1, foretold: true }]);
      await expect(A.locator('[data-fan-entry="A91"]')).toHaveCount(0);
      for (const viewer of others) {
        const packet = await projectedPacket(viewer);
        expect(packet.state.players.A.ex).toMatchObject([{ n: "?", fd: 1, foretold: true }]);
        expect(packet.state.players.A.ex[0]).not.toHaveProperty("cid");
        expect(JSON.stringify(packet)).not.toContain(name);
        const history = await publicEvents(viewer, gameId);
        expect(history.filter(event => event.code === "card.foretell")).toHaveLength(1);
        expect(JSON.stringify(history)).not.toContain(name);
      }
    });
  });
});
