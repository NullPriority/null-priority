import { expect, test } from "@playwright/test";
import path from "node:path";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

test.describe("@interaction-live split mana", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.use({ actionTimeout: 12_000 });
  test.setTimeout(240_000);

  test("storage counters fund an announced split with an explicit snow lot", async ({ browser }, info) => {
    await withGame(browser, "payment", async ({ pages: { A, B }, spectator, gameId }) => {
      const { decision } = await projectedPacket(A);
      const action = decision.legal_actions.find((row: { id: string }) => row.id === "activate:fungal-reaches:ab3");
      const lots = action.form.fields.find((field: { name: string }) => field.name === "mana_pool_payment").rows;
      const snow = lots.find((lot: { label: string }) => lot.label.includes("Snow"));
      expect(lots).toHaveLength(2);
      expect(snow.maximum).toBe(1);
      for (const other of [B, spectator]) {
        expect(JSON.stringify(await projectedPacket(other)).includes(snow.id)).toBe(false);
      }
      const land = A.getByTestId("own-battlefield").getByRole("button", { name: /^Inspect Fungal Reaches/ });
      await land.press("Enter");
      const use = A.locator(".inline-activation").filter({ hasText: "Remove X storage counters" }).first();
      await use.press("Enter");
      const x = A.getByTestId("choice-x");
      await x.fill("3");
      await A.getByRole("spinbutton", { name: "R mana to add" }).fill("1");
      await A.getByRole("spinbutton", { name: "G mana to add" }).fill("2");
      await A.locator(".mana-pool summary").press("Enter");
      await A.getByRole("spinbutton", { name: snow.label, exact: true }).press("ArrowUp");
      if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
        await A.locator("form").filter({ has: x }).screenshot({
          path: path.join(process.env.NP_LAB_CAPTURE, "live-payment.png"), animations: "disabled",
        });
      }
      const command = await submitOnce(A, () => A.getByTestId("submit-choice").press("Enter"), true);
      expect(command.action_id).toBe(action.id);
      expect(command.choices).toMatchObject({ x: 3, mana_output: { R: 1, G: 2 }, mana_pool_payment: { [snow.id]: 1 } });
      await A.reload();
      await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      const after = await projectedPacket(A);
      expect(after.state.players.A.mana).toMatchObject({ R: 1, G: 2, C: 1 });
      expect(after.decision.ctx.mana_pool_rows).toBeUndefined();
      const observed = await projectedPacket(spectator);
      const result = observed.state.players.A.bf.find((card: { id: string }) => card.id === action.source);
      expect(result.ctr).toEqual({ charge: 1 });
      expect((await publicEvents(spectator, gameId)).filter(row => row.code === "mana.ability")).toHaveLength(1);
    });
  });
});
