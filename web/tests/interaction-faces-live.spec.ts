import { expect, test } from "@playwright/test";
import { projectedPacket } from "./support/playtest";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions";

test.describe("@interaction-live split spell faces", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(300_000);
  test.use({ actionTimeout: 16_000 });

  test("cast the second half once and draw two privately", async ({ browser }) => {
    await withGame(browser, "faces", async ({ pages, spectator, gameId }) => {
      const { A, B, C, D } = pages;
      const before = await projectedPacket(A);
      const hand = before.state.players.A.hand.map((card: { id: string }) => card.id);
      const offers = before.decision.legal_actions.filter((action: { card?: string }) => action.card === "A91");
      expect(offers).toHaveLength(2);
      expect(offers).toEqual(expect.arrayContaining([
        expect.objectContaining({ face: "First Draw", cost: "{W}" }),
        expect.objectContaining({ face: "Second Draw", cost: "{3}{U}" }),
      ]));
      const second = offers.find((action: { face: string }) => action.face === "Second Draw");
      for (const viewer of [B, C, D, spectator]) {
        expect(JSON.stringify(await projectedPacket(viewer))).not.toContain("Generic Split Draw");
      }

      await A.getByTestId("tabletop-hand").getByRole("button", { name: /^Generic Split Draw,/ }).press("Enter");
      const dock = A.getByRole("group", { name: "Choose a face to cast" });
      await expect(dock.getByRole("button", { name: /^Cast First Draw/ })).toBeVisible();
      const cast = dock.getByRole("button", { name: /^Cast Second Draw/ });
      await expect(cast).toHaveAccessibleName(/\{3\}\{U\}/);
      const command = await submitOnce(A, () => cast.press("Enter"), true);
      expect(command.action_id).toBe(second.id);
      expect(command.choices).not.toHaveProperty("face");

      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      expect((await projectedPacket(spectator)).state.stack).toMatchObject([
        { kind: "spell", n: "Second Draw", face: 1, m: "{3}{U}", trace: { paid: { mana: { U: 1, C: 3 } } } },
      ]);
      for (const pilot of [A, B, C, D]) {
        const pass = pilot.getByTestId("action-pass");
        await expect(pass).toBeEnabled();
        await submitOnce(pilot, () => pass.press("Enter"));
        await expect(pass).toBeHidden();
      }
      await A.reload();
      await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      const owner = (await projectedPacket(A)).state.players.A;
      const drawn = owner.hand.filter((card: { id: string }) => !hand.includes(card.id));
      expect(drawn).toHaveLength(2);
      const history = await publicEvents(spectator, gameId);
      const casts = history.filter(event => event.code === "stack.cast");
      expect(casts).toHaveLength(1);
      expect(history.filter(event => event.id > casts[0].id && event.code === "card.draw").map(event => event.actor)).toEqual(["A", "A"]);
      for (const viewer of [B, C, D, spectator]) {
        const packet = await projectedPacket(viewer);
        expect(packet.state.stack).toHaveLength(0);
        expect(packet.state.players.A.gy).toContainEqual(expect.objectContaining({ id: "A91" }));
        expect(packet.state.players.A.hand_n).toBe(hand.length + 1);
        for (const card of drawn) expect(JSON.stringify([packet, history])).not.toContain('"' + card.id + '"');
      }
    });
  });
});
