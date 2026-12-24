import { expect, test } from "@playwright/test";
import path from "node:path";
import { projectedPacket } from "./support/playtest";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions";

test.describe("@interaction-live assisted spell", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(300_000);
  test.use({ actionTimeout: 20_000 });

  test("invite one helper and commit both shares only after the caster pays", async ({ browser }, info) => {
    await withGame(browser, "assist", async ({ pages, spectator, gameId }) => {
      const { A, B, C, D } = pages;
      const viewers = [A, B, C, D, spectator];
      const { decision } = await projectedPacket(A);
      const cast = decision.legal_actions.find((action: { id: string }) => action.id === "cast:A91");
      expect(cast.form.variants.options).toMatchObject([{ value: "normal", fields: [
        { name: "assist_helper", required: true, control: "select", options: [{ value: "B" }, { value: "D" }] },
        { name: "targets", schema: { groups: [{ id: "target_0", legal_refs: ["C91", "D91"] }] } },
      ] }]);
      await A.getByTestId("tabletop-hand").getByRole("button", { name: /^Bring Down,/ }).press("Enter");
      await A.getByTestId("choice-assist_helper").selectOption("B");
      await expect(A.getByTestId("submit-choice")).toBeDisabled();
      await A.locator('[data-card-ref="C91"]').first().press("Enter");
      const announce = await submitOnce(A, () => A.getByTestId("submit-choice").press("Enter"));
      expect(announce.action_id).toBe(cast.id);
      expect(announce.choices).toEqual({ cost_option: "normal", assist_helper: "B", targets: { target_0: ["C91"] } });

      async function pending(actor: "A" | "B", stage: string, action: string) {
        const packets = await Promise.all(viewers.map(viewer => projectedPacket(viewer)));
        for (const [index, packet] of packets.entries()) {
          expect(packet.state.assist_cast).toMatchObject({
            caster: "A", helper: "B", spell: "Bring Down", targets: ["C91"], stage,
            requirements: { GENERIC: 3, W: 1 },
          });
          expect(packet.state.assist_cast).not.toHaveProperty("legal_actions");
          expect(packet.state.stack ?? []).toEqual([]);
          expect(packet.state.players.A.mana).toEqual({ W: 1, C: 1 });
          expect(packet.state.players.B.mana).toEqual({ U: 3 });
          if (viewers[index] !== B) expect(JSON.stringify(packet)).not.toContain('"B91"');
          if (viewers[index] !== pages[actor]) expect(packet.decision ?? null).toBeNull();
        }
        const current = packets[viewers.indexOf(pages[actor])].decision;
        expect(current).toMatchObject({ actor, kind: "cast.assist", legal_actions: [{ id: action }] });
        return current;
      }

      for (const [actor, stage] of [["B", "helper_mana"], ["A", "caster_mana"]] as const) {
        await pending(actor, stage, "assist:finish-mana");
        const finish = pages[actor].getByTestId("action-assist:finish-mana");
        await expect(finish).toBeEnabled();
        const command = await submitOnce(pages[actor], () => finish.press("Enter"));
        expect(command.action_id).toBe("assist:finish-mana");
      }
      const invitation = await pending("B", "helper_payment", "assist:contribute");
      expect(invitation.legal_actions[0].form.fields).toMatchObject([
        { name: "assist_amount", control: "integer", minimum: 0, maximum: 3 },
      ]);
      await B.reload();
      await expect(B.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      expect((await projectedPacket(B)).decision.id).toBe(invitation.id);
      await B.getByTestId("choice-assist_amount").fill("2");
      if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
        await B.getByTestId("contextual-decision").screenshot({
          path: path.join(process.env.NP_LAB_CAPTURE, "live-assist.png"), animations: "disabled",
        });
      }
      const contribution = await submitOnce(B, () => B.getByTestId("submit-choice").press("Enter"), true);
      expect(contribution.action_id).toBe("assist:contribute");
      expect(contribution.choices).toEqual({ assist_amount: 2 });
      const payment = await pending("A", "caster_payment", "assist:pay");
      expect(payment.ctx).toMatchObject({ helper_contribution: 2, remaining_requirements: { GENERIC: 1, W: 1 } });
      const pay = A.getByTestId("action-assist:pay");
      await expect(pay).toBeEnabled();
      const paid = await submitOnce(A, () => pay.press("Enter"), true);
      expect(paid.action_id).toBe("assist:pay");

      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      const committed = (await projectedPacket(spectator)).state;
      expect(committed.assist_cast).toBeUndefined();
      expect(committed.stack).toMatchObject([{ n: "Bring Down", ctl: "A", targets: ["C91"] }]);
      expect(committed.players.A.mana).toEqual({});
      expect(committed.players.B.mana).toEqual({ U: 1 });
      expect(committed.players.D.mana).toEqual({ R: 2 });
      for (const pilot of [A, B, C, D]) {
        const pass = pilot.getByTestId("action-pass");
        await expect(pass).toBeEnabled();
        await submitOnce(pilot, () => pass.press("Enter"));
        await expect(pass).toBeHidden();
      }
      for (const viewer of viewers) {
        const packet = await projectedPacket(viewer);
        expect(packet.state.stack ?? []).toEqual([]);
        expect(packet.state.players.A.gy).toMatchObject([{ id: "A91" }]);
        expect(packet.state.players.C.gy).toMatchObject([{ id: "C91" }]);
        expect(packet.state.players.D.bf).toMatchObject([{ id: "D91" }]);
        if (viewer === B) expect(packet.state.players.B.hand).toContainEqual(expect.objectContaining({ id: "B91" }));
        else expect(JSON.stringify(packet)).not.toContain('"B91"');
      }
      const history = await publicEvents(spectator, gameId);
      expect(history.filter(event => event.code === "stack.cast")).toHaveLength(1);
      expect(JSON.stringify(history)).not.toContain('"B91"');
    });
  });
});
