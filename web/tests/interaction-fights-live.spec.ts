import { expect, test } from "@playwright/test";
import { projectedPacket } from "./support/playtest.ts";
import { submitOnce, withGame } from "./support/liveInteractions.ts";

test.describe("@interaction-live Ezuri's Predation", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(220_000);
  test.use({ actionTimeout: 20_000 });

  test("only the original Beasts fight distinct opponents and the pairings survive resolution", async ({ browser }) => {
    await withGame(browser, "fights", async ({ pages: { A, B, C, D }, spectator, gameId }) => {
      const { decision, state } = await projectedPacket(A);
      expect(decision.kind).toBe("choice.apnap");
      expect(decision.legal_actions[0].form.fields).toMatchObject([{
        name: "fight_pairs", control: "object_map", minimum: 2, keys: ["T1", "T2"],
        options: [{ value: "predation-lifelink" }, { value: "predation-other" }],
      }]);
      const beasts = (cards: { id: string; n: string }[]) =>
        cards.filter(card => card.n === "Phyrexian Beast Token").map(card => card.id).sort();
      expect(beasts(state.players.A.bf)).toEqual(["T1", "T2", "T3", "T4"]);
      const controls = 'select[data-testid^="choice-fight_pairs-"]';
      const field = A.getByTestId("meridian-field");
      await expect(A.locator(controls)).toHaveCount(0);
      const selectCard = async (ref: string) => {
        await field.locator('[data-scene-key][data-card-ref="' + ref + '"]').first().press("Enter");
      };
      await selectCard("T1");
      await selectCard("predation-lifelink");
      await A.getByRole("button", { name: "Show choices", exact: true }).press("Enter");
      await expect(A.locator(controls)).toHaveCount(2);
      for (const viewer of [B, C, D, spectator]) {
        expect((await projectedPacket(viewer)).decision ?? null).toBeNull();
        await expect(viewer.locator(controls)).toHaveCount(0);
      }

      const first = A.getByTestId("choice-fight_pairs-T1");
      const second = A.getByTestId("choice-fight_pairs-T2");
      const confirm = A.getByTestId("submit-choice");
      const bat = second.locator('option[value="predation-lifelink"]');
      const body = second.locator('option[value="predation-other"]');
      await expect(bat).toContainText("Vampire Nighthawk");
      await expect(body).toContainText("Generic Bound Body");
      await expect(confirm).toBeDisabled();
      await expect(first).toHaveValue("predation-lifelink");
      await expect(bat).toHaveJSProperty("disabled", true);
      await expect(confirm).toBeDisabled();
      await first.selectOption("predation-other");
      await expect(body).toHaveJSProperty("disabled", true);
      await expect(bat).toHaveJSProperty("disabled", false);
      await expect(confirm).toBeDisabled();
      await second.selectOption("predation-lifelink");
      await expect(first.locator('option[value="predation-lifelink"]')).toHaveJSProperty("disabled", true);
      await expect(confirm).toBeEnabled();
      const command = await submitOnce(A, () => confirm.click(), true);
      expect(command.choices).toEqual({ fight_pairs: { T1: "predation-other", T2: "predation-lifelink" } });

      await A.reload();
      await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      await expect(A.locator(controls)).toHaveCount(0);
      for (const viewer of [A, B, C, spectator]) {
        const { players } = (await projectedPacket(viewer)).state;
        expect(beasts(players.A.bf)).toEqual(["T1", "T3", "T4"]);
        expect(players.B.life).toBe(state.players.B.life + 2);
        expect(players.B.gy).toContainEqual(expect.objectContaining({ n: "Vampire Nighthawk" }));
        expect(players.C.gy).toEqual([]);
        expect(players.C.bf).toContainEqual(expect.objectContaining({
          id: "predation-other", n: "Generic Bound Body", dmg: 4,
        }));
      }
    });
  });
});
