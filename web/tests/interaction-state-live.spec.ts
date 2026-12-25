import { expect, test } from "@playwright/test";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

test.describe("@interaction-live legend rule", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated server with native scenes");
  test.setTimeout(220_000);
  test.use({ actionTimeout: 20_000 });

  test("each controller keeps one legend before the others move together", async ({ browser }) => {
    await withGame(browser, "state", async ({ pages, spectator, gameId }) => {
      const { A, B, C, D } = pages;
      const viewers = [A, B, C, D, spectator];
      const candidates = /^choice-card-[ABCD]01$/;
      for (const seat of ["C", "A"] as const) {
        const actor = pages[seat];
        const keep = seat + "01";
        const other = seat === "C" ? "D01" : "B01";
        await expect(actor.getByTestId("choice-card-" + keep)).toBeVisible();
        const before = await projectedPacket(actor);
        expect(before.decision).toMatchObject({ kind: "state.legend", actor: seat });
        await actor.reload();
        await expect(actor.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
        await expect(actor.getByTestId(candidates)).toHaveCount(2);
        expect((await projectedPacket(actor)).decision.id).toBe(before.decision.id);
        for (const viewer of viewers) {
          const { decision, state } = await projectedPacket(viewer);
          expect(state.players.A.bf).toHaveLength(2);
          expect(state.players.C.bf).toHaveLength(2);
          if (viewer !== actor) {
            expect(decision ?? null).toBeNull();
            await expect(viewer.getByTestId(candidates)).toHaveCount(0);
          }
          if (viewer !== C) expect(JSON.stringify(state.players.C)).not.toContain("Counterspell");
        }
        await expect(actor.getByTestId("choice-card-" + other)).toBeEnabled();
        const card = actor.getByTestId("choice-card-" + keep);
        await card.press("Space");
        await expect(card).toHaveAttribute("aria-pressed", "true");
        const sent = await submitOnce(actor, () => actor.getByTestId("submit-choice").press("Enter"), true);
        expect(sent).toMatchObject({ action_id: "choose", choices: { card: keep } });
      }

      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      for (const viewer of viewers) {
        await expect.poll(async () => (await projectedPacket(viewer)).state.players.B.gy.length).toBe(1);
        const { state, decision } = await projectedPacket(viewer);
        expect(decision?.kind).not.toBe("state.legend");
        for (const seat of ["A", "B", "C", "D"]) {
          const kept = seat === "A" || seat === "C";
          const commander = [{ id: seat + "01", n: "Isamaru, Hound of Konda" }];
          expect(state.players[seat].bf).toMatchObject(kept ? commander : []);
          expect(state.players[seat].gy).toMatchObject(kept ? [] : commander);
        }
      }
      const events = await publicEvents(spectator, gameId);
      expect(events.filter(row => row.code === "state.legend")).toHaveLength(2);
    });
  });
});
