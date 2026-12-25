import { expect, test, type Page } from "@playwright/test";
import { projectedPacket } from "./support/playtest.ts";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";

async function bearCounters(page: Page) {
  const { players } = (await projectedPacket(page)).state;
  return ["A", "B"].map(seat => players[seat].bf.find(
    (card: { n: string }) => card.n === "Grizzly Bears",
  ).ctr ?? {});
}

test.describe("@interaction-live counter replacement order", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated server with native scenes");
  test.setTimeout(220_000);
  test.use({ actionTimeout: 20_000 });

  test("Nesting Grounds waits for the affected player and commits one ordered transfer", async ({ browser }) => {
    await withGame(browser, "replacement", async ({ pages: { A, B }, spectator, gameId }) => {
      const kind = (await projectedPacket(A)).decision;
      await A.getByTestId("choice-counter_kind").selectOption("+1/+1");
      const answer = await submitOnce(A, () => A.getByTestId("submit-choice").press("Enter"), true);
      expect(answer.decision_id).toBe(kind.id);
      expect(answer.choices).toEqual({ counter_kind: "+1/+1" });

      const order = B.getByTestId("choice-replacement");
      await expect(order).toBeVisible();
      const pending = (await projectedPacket(B)).decision;
      expect(pending.kind).toBe("replacement.order");
      expect(pending.actor).toBe("B");
      for (const viewer of [A, spectator]) {
        expect((await projectedPacket(viewer)).decision ?? null).toBeNull();
        await expect(viewer.getByTestId("choice-replacement")).toHaveCount(0);
        expect(await bearCounters(viewer)).toEqual([{ "+1/+1": 2, charge: 1 }, {}]);
      }
      await B.reload();
      await expect(order).toBeVisible();
      const reconnected = await projectedPacket(B);
      const decision = reconnected.decision;
      expect(decision.id).toBe(pending.id);
      const sources = reconnected.state.players.B.bf;
      const scales = sources.find((card: { n: string }) => card.n === "Hardened Scales");
      const issued = decision.ctx.options.find((option: { source: string }) => option.source === scales.id);
      expect(issued.id).toBeTruthy();
      await expect(order.locator("option")).toHaveCount(2);
      await expect(order).toContainText("Hardened Scales");
      await expect(order).toContainText("Doubling Season");
      await order.selectOption(issued.id);
      const command = await submitOnce(B, () => B.getByTestId("submit-choice").press("Enter"), true);
      expect(command.decision_id).toBe(decision.id);
      expect(command.choices).toEqual({ replacement: issued.id });

      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      for (const viewer of [A, B, spectator]) {
        expect(await bearCounters(viewer)).toEqual([{ "+1/+1": 1, charge: 1 }, { "+1/+1": 4 }]);
        const events = await publicEvents(viewer, gameId);
        expect(events.filter(row => row.code === "replacement.apply")).toHaveLength(2);
        expect(events.filter(row => row.code === "counter.add")).toHaveLength(1);
      }
    });
  });
});
