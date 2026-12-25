import { expect, test, type Page } from "@playwright/test";
import { projectedPacket } from "./support/playtest.ts";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";

type Arrival = { id: string; name: string };

async function order(page: Page, seat: string) {
  const { decision } = await projectedPacket(page);
  expect(decision.kind).toBe("graveyard.order");
  expect(decision.actor).toBe(seat);
  expect(decision.ctx.order).toBe("bottom_to_top");
  const cards: Arrival[] = decision.ctx.objects;
  expect(cards.map(card => card.name)).toEqual(["Forest", "Grizzly Bears"]);
  const form = page.getByTestId("contextual-decision");
  const rows = form.locator(".choice-order li");
  await expect(rows).toHaveCount(2);
  await expect(rows.first()).toContainText(cards[0].name);
  await expect(rows.last()).toContainText(cards[1].name);
  await rows.last().getByRole("button", { name: /earlier/i }).press("Enter");
  await expect(rows.first()).toContainText(cards[1].name);
  const command = await submitOnce(page, () => page.getByTestId("submit-choice").press("Enter"), true);
  expect(command.action_id).toBe("order");
  expect(command.choices).toEqual({ cards: [cards[1].id, cards[0].id] });
  return cards.map(card => card.id);
}

test.describe("@interaction-live simultaneous graveyard entry", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated server with native scenes");
  test.setTimeout(220_000);
  test.use({ actionTimeout: 20_000 });

  test("each owner orders privately before the entire graveyard batch arrives", async ({ browser }) => {
    await withGame(browser, "grave-order", async ({ pages: { A, B, C }, spectator, gameId }) => {
      for (const viewer of [B, C, spectator]) {
        expect((await projectedPacket(viewer)).decision ?? null).toBeNull();
      }
      const first = await order(A, "A");
      for (const viewer of [B, C, spectator]) {
        const packet = await projectedPacket(viewer);
        for (const ref of first) expect(JSON.stringify(packet).includes(ref)).toBe(false);
        for (const seat of ["A", "C"]) expect(packet.state.players[seat].gy).toEqual([]);
      }
      await C.reload();
      await expect(C.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      await order(C, "C");
      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      for (const viewer of [A, B, C, spectator]) {
        const { state } = await projectedPacket(viewer);
        for (const seat of ["A", "C"]) {
          expect(state.players[seat].gy.map((card: { n: string }) => card.n)).toEqual(["Grizzly Bears", "Forest"]);
        }
      }
      const history = await publicEvents(spectator, gameId);
      expect(history.filter(row => row.code === "zone.move")).toHaveLength(4);
    });
  });
});
