import { expect, test, type Page } from "@playwright/test";
import { projectedPacket } from "./support/playtest.ts";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";

async function ringCounters(page: Page) {
  const packet = await projectedPacket(page);
  const ring = packet.state.players.B.bf.find((card: { n: string }) => card.n === "Sol Ring");
  return ring?.ctr;
}

test.describe("@interaction-live counter quantities", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated server with native scenes");
  test.setTimeout(220_000);
  test.use({ actionTimeout: 20_000 });

  test("split Glissa's removal across counter kinds and persist one batch", async ({ browser }) => {
    await withGame(browser, "distribution", async ({ pages: { A, B }, spectator, gameId }) => {
      const issued = (await projectedPacket(A)).decision;
      expect(issued.legal_actions[0].form.fields[0]).toMatchObject({
        name: "counter_amounts", control: "quantity_map", maximum_total: 3,
      });
      for (const viewer of [B, spectator]) {
        expect((await projectedPacket(viewer)).decision ?? null).toBeNull();
        await expect(viewer.getByTestId("choice-counter_amounts-charge")).toHaveCount(0);
        expect(await ringCounters(viewer)).toEqual({ charge: 2, oil: 1, shield: 2 });
      }
      const form = A.getByTestId("contextual-decision");
      const oil = form.getByRole("spinbutton", { name: "Oil" });
      await expect(form).toContainText("Oil · 1 available");
      await expect(oil).toHaveAttribute("aria-valuemax", "1");
      await oil.fill("2");
      await expect(oil).toHaveAttribute("aria-invalid", "true");
      await oil.fill("0");
      await form.getByRole("spinbutton", { name: "Charge" }).press("ArrowUp");
      await form.getByRole("spinbutton", { name: "Shield" }).fill("2");
      await expect(form).toContainText("3 of 3 assigned");
      const command = await submitOnce(A, () => A.getByTestId("submit-choice").press("Enter"), true);
      expect(command.choices).toEqual({ counter_amounts: { charge: 1, shield: 2 } });
      await A.reload();
      await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      for (const viewer of [A, B, spectator]) {
        expect(await ringCounters(viewer)).toEqual({ charge: 1, oil: 1 });
        const history = await publicEvents(viewer, gameId);
        expect(history.filter(row => row.code === "permanent.counters_removed")).toHaveLength(1);
      }
    });
  });
});
