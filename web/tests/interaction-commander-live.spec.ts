import { expect, test } from "@playwright/test";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

test.describe("@interaction-live commander graveyard choice", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated server with native scenes");
  test.setTimeout(220_000);
  test.use({ actionTimeout: 20_000 });

  for (const action of ["command", "remain"] as const) {
    test(`only the owner can choose ${action} after reconnecting`, async ({ browser }) => {
      await withGame(browser, "commander", async ({ pages: { A, B, C, D }, spectator, gameId }) => {
        const commander = [{ n: "Isamaru, Hound of Konda" }];
        const before = await projectedPacket(A);
        expect(before.decision).toMatchObject({ kind: "state.commander_zone", actor: "A" });
        for (const viewer of [B, C, D, spectator]) {
          const packet = await projectedPacket(viewer);
          expect(packet.decision ?? null).toBeNull();
          expect(packet.state.players.A.gy).toMatchObject(commander);
          expect(packet.state.players.A.cmd).toEqual([]);
          await expect(viewer.getByTestId(/^action-(command|remain)$/)).toHaveCount(0);
        }
        await A.reload();
        await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
        expect((await projectedPacket(A)).decision.id).toBe(before.decision.id);
        await expect(A.getByTestId("action-command")).toBeEnabled();
        await expect(A.getByTestId("action-remain")).toBeEnabled();
        const envelope = await submitOnce(A, () => A.getByTestId(`action-${action}`).press("Enter"), true);
        expect(envelope.action_id).toBe(action);
        await spectator.reload();
        await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
        for (const viewer of [A, B, C, D, spectator]) {
          const { state, decision } = await projectedPacket(viewer);
          expect(decision?.kind).not.toBe("state.commander_zone");
          expect(state.players.A.gy).toMatchObject(action === "remain" ? commander : []);
          expect(state.players.A.cmd).toMatchObject(action === "command" ? commander : []);
        }
        const events = await publicEvents(spectator, gameId);
        expect(events.filter(row => row.code === "state.commander_zone")).toHaveLength(1);
      });
    });
  }
});
