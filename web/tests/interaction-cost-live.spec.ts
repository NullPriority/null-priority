import { expect, test } from "@playwright/test";
import path from "node:path";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions";
import { projectedPacket } from "./support/playtest";

test.describe("@interaction-live alternative spell payment", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(300_000);
  test.use({ actionTimeout: 16_000 });

  test("pay one life and exile one blue card to counter only the chosen Bolt", async ({ browser }, info) => {
    await withGame(browser, "cost", async ({ pages, spectator, gameId }) => {
      const { A, B, C, D } = pages;
      const { decision, state } = await projectedPacket(A);
      const action = decision.legal_actions.find((row: { id: string }) => row.id === "cast:A91");
      const cost = "plain-alternative-ab1";
      expect(action.form.variants).toMatchObject({
        default: "normal", options: [{ value: "normal" }, { value: cost, fields: [
          { name: "exile_cards", control: "refs", minimum: 1, maximum: 1,
            options: [{ value: "A92" }, { value: "A93" }] },
          { name: "targets", control: "targets", schema: { groups: [
            { id: "target_0", min: 1, max: 1, legal_refs: ["S1", "S2"] },
          ] } },
        ] }],
      });
      await A.getByTestId("tabletop-hand").getByRole("button", { name: /^Force of Will,/ }).press("Enter");
      await A.getByTestId("choice-cost_option").selectOption(cost);
      const confirm = A.getByTestId("submit-choice");
      await expect(confirm).toBeDisabled();
      await A.locator('[data-stack-ref="S2"]').getByRole("button", { name: /^Select / }).press("Enter");
      await expect(confirm).toBeDisabled();
      await A.getByTestId("choice-exile_cards-A93").press("Space");
      await expect(A.getByTestId("choice-exile_cards-A93")).toBeChecked();
      await expect(confirm).toBeEnabled();
      for (const viewer of [B, C, D, spectator]) {
        expect(JSON.stringify(await projectedPacket(viewer))).not.toMatch(/"A9[1-4]"/);
        await expect(viewer.getByTestId("choice-exile_cards-A93")).toHaveCount(0);
      }
      if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
        await A.getByTestId("public-action-draft").screenshot({
          path: path.join(process.env.NP_LAB_CAPTURE, "live-cost.png"), animations: "disabled",
        });
      }
      const command = await submitOnce(A, () => confirm.press("Enter"), true);
      expect(command.action_id).toBe(action.id);
      expect(command.choices).toEqual({ cost_option: cost, targets: { target_0: ["S2"] }, exile_cards: ["A93"] });
      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      expect((await projectedPacket(spectator)).state.stack).toMatchObject([
        { n: "Force of Will", targets: ["S2"] }, { id: "S2", targets: ["B"] }, { id: "S1", targets: ["C"] },
      ]);
      for (const pilot of [A, B, C, D]) {
        const pass = pilot.getByTestId("action-pass");
        await expect(pass).toBeEnabled();
        await submitOnce(pilot, () => pass.press("Enter"));
        await expect(pass).toBeHidden();
      }
      await A.reload();
      await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      for (const viewer of [A, B, C, D, spectator]) {
        const packet = await projectedPacket(viewer);
        const players = packet.state.players;
        expect(packet.state.stack).toMatchObject([{ id: "S1", n: "Lightning Bolt", targets: ["C"] }]);
        expect(players.A.life).toBe(state.players.A.life - 1);
        expect(players.A.mana).toEqual(state.players.A.mana);
        expect(players.A.hand_n).toBe(state.players.A.hand_n - 2);
        expect(players.A.ex).toMatchObject([{ id: "A93", n: "Opt" }]);
        expect(players.A.gy).toMatchObject([{ id: "A91" }]);
        expect(players.D.gy).toMatchObject([{ id: "D91" }]);
        if (viewer === A) expect(players.A.hand).toContainEqual(expect.objectContaining({ id: "A92" }));
        else expect(JSON.stringify(packet)).not.toMatch(/"A9[24]"/);
      }
      const history = await publicEvents(spectator, gameId);
      expect(history.filter(event => event.code === "stack.cast" && event.actor === "A")).toHaveLength(1);
      expect(JSON.stringify(history)).not.toMatch(/"A9[24]"/);
    });
  });
});
