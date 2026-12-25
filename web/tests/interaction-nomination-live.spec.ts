import { expect, test } from "@playwright/test";
import path from "node:path";
import { projectedPacket } from "./support/playtest.ts";
import { submitOnce, withGame } from "./support/liveInteractions.ts";

test.describe("@interaction-live exchange nomination", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(240_000);
  test.use({ actionTimeout: 16_000 });

  test("the trigger controller nominates a surviving seat, which chooses the target", async ({ browser }, info) => {
    await withGame(browser, "nomination", async ({ pages: { A, B, C }, spectator, gameId }) => {
      const { decision } = await projectedPacket(A);
      expect(decision.kind).toBe("trigger.nominate");
      expect(decision.actor).toBe("A");
      expect(decision.legal_actions.map((offer: { id: string }) => offer.id)).toEqual(["nominate:B", "nominate:C"]);
      const panel = A.getByTestId("adaptive-decision");
      await expect(panel).toContainText("Choose a player to select the exchange target.");
      const nominate = panel.getByTestId("submit-choice");
      await expect(nominate).toBeDisabled();
      await A.locator('[data-seat-target="B"]').press("Enter");
      await expect(nominate).toHaveText("Nominate Seat B");
      await A.locator('[data-seat-target="C"]').click();
      await expect(nominate).toHaveText("Nominate Seat C");
      for (const other of [B, C, spectator]) {
        expect((await projectedPacket(other)).decision ?? null).toBeNull();
        await expect(other.getByRole("button", { name: /Nominate Seat/ })).toHaveCount(0);
      }
      if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
        await panel.locator("dialog").screenshot({
          path: path.join(process.env.NP_LAB_CAPTURE, "live-nomination.png"), animations: "disabled",
        });
      }
      const nomination = await submitOnce(A, () => nominate.press("Enter"), true);
      expect(nomination.action_id).toBe("nominate:C");
      expect(nomination.choices).toEqual({});
      await C.reload();
      await expect(C.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      const next = (await projectedPacket(C)).decision;
      expect(next.kind).toBe("semantic.target");
      expect(next.actor).toBe("C");
      expect(next.ctx.target_schema.legal_refs).toEqual(["A91", "B91"]);
      for (const other of [A, B, spectator]) {
        expect((await projectedPacket(other)).decision ?? null).toBeNull();
        await expect(other.getByTestId("choice-target-A91")).toHaveCount(0);
      }
      await expect(C.getByTestId("choice-target-A91")).toHaveCount(0);
      await C.locator('[data-scene-key][data-card-ref="A91"]').first().press("Enter");
      await expect(C.getByTestId("submit-choice")).toContainText("Lotus Field");
      const choice = await submitOnce(C, () => C.getByTestId("submit-choice").press("Enter"), true);
      expect(choice.action_id).toBe("choose");
      expect(choice.choices).toEqual({ targets: { target_0: ["A91"] } });
      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      expect((await projectedPacket(spectator)).state.stack).toMatchObject([
        { id: next.ctx.stack, kind: "triggered_ability", ctl: "A", targets: ["A91"] },
      ]);
    });
  });
});
