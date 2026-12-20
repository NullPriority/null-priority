import { expect, test } from "@playwright/test";
import path from "node:path";
import { projectedPacket } from "./support/playtest";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions";

test.describe("@interaction-live repeated mode occurrences", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(300_000);
  test.use({ actionTimeout: 16_000 });

  test("cast the second mode twice with independent targets and private draws", async ({ browser }, info) => {
    await withGame(browser, "modes", async ({ pages, spectator, gameId }) => {
      const { A, B, C } = pages;
      const { decision } = await projectedPacket(A);
      const action = decision.legal_actions.find((row: { id: string }) => row.id === "cast:A91");
      const modes = ["mode_2", "mode_2_repeat_2"];
      const cost = "normal+pawprint:" + modes.join(",");
      const offer = action.form.variants.options.find((row: { value: string }) => row.value === cost);
      const schema = offer.fields[0].schema;
      expect(schema.legal_modes).toEqual(modes);
      for (const mode of modes) {
        expect(schema.mode_schemas[mode].groups).toMatchObject([
          { id: mode + "_target_1", min: 1, max: 1, legal_refs: ["B91", "C91"] },
        ]);
      }
      const hands = await Promise.all([B, C].map(async (page, index) =>
        (await projectedPacket(page)).state.players[index ? "C" : "B"].hand.map((card: { id: string }) => card.id)));
      await A.getByTestId("tabletop-hand").getByRole("button", { name: /^Season of the Burrow,/ }).press("Enter");
      await A.getByTestId("choice-cost_option").selectOption(cost);
      const draft = A.getByTestId("public-action-draft");
      const included = draft.getByRole("group", { name: "Modes included in this cost" });
      await expect(included).toContainText("2×");
      await expect(included).toContainText("Exile target nonland permanent");
      await expect(draft.getByRole("checkbox")).toHaveCount(0);
      for (const occurrence of [1, 2]) await expect(draft.getByText("Use " + occurrence + " of Mode 2", { exact: false })).toBeVisible();
      const confirm = A.getByTestId("submit-choice");
      await expect(confirm).toBeDisabled();
      await A.locator('[data-card-ref="B91"]').first().press("Enter");
      await expect(confirm).toBeDisabled();
      await A.locator('[data-card-ref="C91"]').first().press("Enter");
      await expect(confirm).toBeEnabled();
      if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
        await draft.screenshot({ path: path.join(process.env.NP_LAB_CAPTURE, "live-modes.png"), animations: "disabled" });
      }
      const command = await submitOnce(A, () => confirm.press("Enter"), true);
      expect(command.action_id).toBe(action.id);
      expect(command.choices).toEqual({ cost_option: cost, modes,
        targets: { mode_2_target_1: ["B91"], mode_2_repeat_2_target_1: ["C91"] } });
      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      expect((await projectedPacket(spectator)).state.stack).toMatchObject([
        { kind: "spell", n: "Season of the Burrow", modes, targets: ["B91", "C91"] },
      ]);
      for (const pilot of Object.values(pages)) {
        const pass = pilot.getByTestId("action-pass");
        await expect(pass).toBeEnabled();
        await submitOnce(pilot, () => pass.press("Enter"));
        await expect(pass).toBeHidden();
      }
      await B.reload();
      await expect(B.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      const observed = await Promise.all([A, B, C, pages.D, spectator].map(page => projectedPacket(page)));
      const history = await publicEvents(spectator, gameId);
      const casts = history.filter(event => event.code === "stack.cast");
      expect(casts).toHaveLength(1);
      const resolution = history.filter(event => event.id > casts[0].id);
      expect(resolution.filter(event => event.code === "permanent.exile")).toHaveLength(2);
      expect(resolution.filter(event => event.code === "card.draw").map(event => event.actor)).toEqual(["B", "C"]);
      for (const [index, seat] of ["B", "C"].entries()) {
        const owner = observed[index + 1].state.players[seat];
        const drawn = owner.hand.filter((card: { id: string }) => !hands[index].includes(card.id));
        expect(drawn).toHaveLength(1);
        for (const [viewer, packet] of observed.entries()) {
          const player = packet.state.players[seat];
          expect(player.ex).toContainEqual(expect.objectContaining({ id: seat + "91" }));
          expect(player.hand_n).toBe(hands[index].length + 1);
          if (viewer !== index + 1) expect(JSON.stringify(packet).includes(drawn[0].id)).toBe(false);
        }
        expect(JSON.stringify(history).includes(drawn[0].id)).toBe(false);
      }
      await expect(spectator.locator('[data-card-ref="B92"]').first()).toBeVisible();
    });
  });
});
