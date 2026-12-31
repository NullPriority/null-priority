import { expect, test } from "@playwright/test";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

test.describe("@interaction-live Siege protector", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(240_000);
  test.use({ actionTimeout: 15_000 });

  test("the controller chooses an opponent and everyone sees the protected Siege", async ({ browser }) => {
    await withGame(browser, "battle", async ({ pages: { A, B, C, D }, spectator, gameId }) => {
      const { decision } = await projectedPacket(A);
      expect(decision).toMatchObject({
        kind: "battle.enter_protector", actor: "A",
        ctx: { battle: "A91", name: "Invasion of Ikoria", protectors: ["B", "C", "D"] },
      });
      expect(decision.legal_actions[0].form.fields).toMatchObject([{
        name: "protector", control: "select", required: true,
        options: [{ value: "B" }, { value: "C" }, { value: "D" }],
      }]);
      for (const viewer of [B, C, D, spectator]) {
        const packet = await projectedPacket(viewer);
        expect(packet.decision ?? null).toBeNull();
        expect(JSON.stringify(packet)).not.toContain(decision.cap);
        await expect(viewer.getByTestId("submit-choice")).toHaveCount(0);
      }
      const field = A.getByTestId("meridian-field");
      await field.locator('[data-seat-target="C"]').click();
      const command = await submitOnce(A, () => A.getByTestId("submit-choice").press("Enter"), true);
      expect(command.action_id).toBe("choose");
      expect(command.choices).toEqual({ protector: "C" });

      await Promise.all([A, B, C, D, spectator].map(async viewer => {
        await viewer.reload();
        await expect(viewer.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
        const { state } = await projectedPacket(viewer);
        expect(state.players.A.bf).toMatchObject([{
          id: "A91", n: "Invasion of Ikoria", protect: "C", ctr: { defense: 6 },
        }]);
        expect(state.stack).toMatchObject([{ kind: "triggered_ability", ctl: "A", n: "Invasion of Ikoria" }]);
        const history = await publicEvents(viewer, gameId);
        expect(history.filter(row => row.code === "battle.protector.chosen")).toHaveLength(1);
      }));
    });
  });
});
