import { expect, test } from "@playwright/test";
import path from "node:path";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions";
import { projectedPacket } from "./support/playtest";

test.describe("@interaction-live graveyard casting method", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(300_000);
  test.use({ actionTimeout: 16_000 });

  test("cast the owned Think Twice for Flashback, draw privately and exile it", async ({ browser }, info) => {
    await withGame(browser, "method", async ({ pages, spectator, gameId }) => {
      const { A, B, C, D } = pages;
      const { state, decision } = await projectedPacket(A);
      const hand = state.players.A.hand.map((card: { id: string }) => card.id);
      const casts = decision.legal_actions.filter((row: { action: string }) => row.action === "cast");
      expect(casts).toMatchObject([{
        id: "cast:A91", card: "A91", from: "graveyard", cost: "{1}{U}",
        cost_options: [{ id: "flashback", kind: "alternate", requirements: { GENERIC: 2, U: 1 } }],
        form: { variants: { field: "cost_option", default: "flashback", options: [{ value: "flashback" }] } },
      }]);
      for (const viewer of [B, C, D, spectator]) {
        const before = await projectedPacket(viewer);
        expect(before.state.players.A.gy).toMatchObject([{ id: "A91", n: "Think Twice" }]);
        expect(before.state.players.B.gy).toMatchObject([{ id: "B91", n: "Think Twice" }]);
        expect(before.decision ?? null).toBeNull();
        await expect(viewer.getByTestId("hand-zone-offers").getByText("Think Twice", { exact: true })).toHaveCount(0);
      }
      const offer = A.getByTestId("tabletop-hand").getByRole("button", { name: /^Think Twice, A · Graveyard/ });
      await expect(offer).toBeVisible();
      // The compact price is replaced by a full artwork preview on hover.
      await A.mouse.move(1, 1);
      const price = offer.getByTestId("card-offer-cost");
      await expect(price).toBeVisible();
      await expect(price.locator(".ms-2")).toHaveCount(1);
      await expect(price.locator(".ms-u")).toHaveCount(1);
      if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
        await A.getByTestId("tabletop-hand").screenshot({
          path: path.join(process.env.NP_LAB_CAPTURE, "live-method.png"), animations: "disabled",
        });
      }
      await offer.press("Enter");
      const confirm = A.getByTestId("choice-dialog").getByTestId("submit-choice");
      await expect(confirm).toBeEnabled();
      const command = await submitOnce(A, () => confirm.press("Enter"), true);
      expect(command.action_id).toBe(casts[0].id);
      expect(command.choices).toEqual({ cost_option: "flashback" });
      await expect(offer).toHaveCount(0);
      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      const pending = (await projectedPacket(spectator)).state;
      expect(pending.stack).toMatchObject([{ n: "Think Twice", kind: "spell", ctl: "A", from: "graveyard" }]);
      expect(pending.players.A.gy).toEqual([]);
      expect(pending.players.A.mana).toEqual({});
      expect(pending.players.A.hand_n).toBe(hand.length);
      for (const pilot of [A, B, C, D]) {
        const pass = pilot.getByTestId("action-pass");
        await expect(pass).toBeEnabled();
        await submitOnce(pilot, () => pass.press("Enter"));
        await expect(pass).toBeHidden();
      }
      await A.reload();
      await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      const owner = await projectedPacket(A);
      const draws = owner.state.players.A.hand.filter((card: { id: string }) => !hand.includes(card.id));
      expect(draws).toHaveLength(1);
      await expect(offer).toHaveCount(0);
      for (const viewer of [A, B, C, D, spectator]) {
        const packet = await projectedPacket(viewer);
        const players = packet.state.players;
        expect(packet.state.stack ?? []).toEqual([]);
        expect(players.A.ex).toMatchObject([{ id: "A91", n: "Think Twice" }]);
        expect(players.A.gy).toEqual([]);
        expect(players.B.gy).toMatchObject([{ id: "B91", n: "Think Twice" }]);
        expect(players.A.hand_n).toBe(hand.length + 1);
        if (viewer !== A) expect(JSON.stringify(packet)).not.toContain(JSON.stringify(draws[0].id));
      }
      const history = await publicEvents(spectator, gameId);
      expect(history.filter(event => event.code === "stack.cast")).toHaveLength(1);
      expect(JSON.stringify(history)).not.toContain(JSON.stringify(draws[0].id));
    });
  });
});
