import { readOutcomes } from "../src/outcomes.ts";
import { expect, test } from "@playwright/test";
import { openResults, publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

test.describe("@interaction-live Delina repeat roll", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated server with native scenes");
  test.setTimeout(270_000);
  test.use({ actionTimeout: 20_000 });

  for (const choice of ["apply", "decline"] as const) {
    test(`reconnect after the first copy and ${choice} another roll`, async ({ browser }) => {
      await withGame(browser, "repeat", async ({ pages: { A, B }, spectator, gameId }) => {
        const rollEvents = async () => (await publicEvents(spectator, gameId)).filter(e => e.code === "die.roll");
        const tokens = async () => (await projectedPacket(spectator)).state.players.A.bf
          .filter((card: { tok?: number }) => card.tok).length;
        const offer = A.getByTestId("contextual-decision");
        await expect(offer.getByTestId("decision-apply")).toHaveText("Roll again");
        await expect(offer.getByTestId("decision-decline")).toHaveText("Stop");
        const before = (await projectedPacket(A)).decision;
        expect(before.ctx.operation).toBe("offer_optional_effect");
        const first = await rollEvents();
        expect(first).toHaveLength(1);
        expect(first[0].result_v1).toBeDefined();
        expect(await tokens()).toBe(1);
        for (const observer of [B, spectator]) {
          expect((await projectedPacket(observer)).decision ?? null).toBeNull();
          await expect(observer.getByTestId("decision-apply")).toHaveCount(0);
        }
        await A.reload();
        await expect(offer.getByTestId("decision-decline")).toBeVisible();
        expect((await projectedPacket(A)).decision.id).toBe(before.id);
        expect(await rollEvents()).toEqual(first);
        const command = await submitOnce(A, () => offer.getByTestId("decision-" + choice).press("Enter"), true);
        expect(command.choices).toEqual({ choice });
        await expect.poll(async () => (await projectedPacket(A)).decision?.id).not.toBe(before.id);
        await expect(offer.getByTestId("decision-apply")).toHaveCount(0);
        if (choice === "apply") {
          await expect.poll(async () => (await projectedPacket(A)).decision?.ctx?.operation)
            .toBe("choose_fixed_attacking_token_destinations");
        }
        await spectator.reload();
        await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
        const rolls = await rollEvents();
        expect(rolls).toHaveLength(choice === "apply" ? 2 : 1);
        expect(rolls[0]).toEqual(first[0]);
        for (const roll of rolls) expect(roll.result_v1).toBeDefined();
        const tray = await openResults(spectator);
        // The second roll is separated by an issued decision. It must not
        // be merged with the first or imply a face absent from the receipt.
        await expect(tray.locator(".die-mark")).toHaveCount(1);
        if (choice === "apply") {
          const last = readOutcomes(rolls)[1];
          expect(last?.kind).toBe("die");
          if (last?.kind !== "die") throw new Error("Expected die result");
          await expect(tray.locator(".outcome-answer strong")).toHaveText(String(last.effective));
          await tray.getByRole("button", { name: "Older results" }).click();
        }
        await expect(tray.locator(".outcome-answer strong")).toHaveText("15");
        await expect(tray).toContainText("Effective result · Face unavailable");
        await expect(tray.locator(".die-mark")).toHaveText("d20");
        // A second copy cannot enter before the controller chooses its destination.
        expect(await tokens()).toBe(1);
        expect((await projectedPacket(spectator)).decision ?? null).toBeNull();
        expect(await rollEvents()).toEqual(rolls);
      });
    });
  }
});
