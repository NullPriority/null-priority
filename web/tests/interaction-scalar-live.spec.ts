import { expect, test, type Page } from "@playwright/test";
import { projectedPacket } from "./support/playtest.ts";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";

type Seat = "A" | "B" | "C" | "D";
type Card = { id: string };

async function reconnect(page: Page, gameId: string) {
  await page.reload();
  await expect(page.locator(".game-shell")).toHaveAttribute("data-game-id", gameId, { timeout: 40_000 });
}

async function privateDraws(owner: Page, seat: Seat, before: Card[], count: number, observers: Page[]) {
  const known = new Set(before.map(card => card.id));
  const current: Card[] = (await projectedPacket(owner)).state.players[seat].hand;
  const drawn = current.filter(card => !known.has(card.id));
  expect(drawn).toHaveLength(count);
  for (const observer of observers) {
    const packet = await projectedPacket(observer);
    expect(packet.state.players[seat].hand).toBeUndefined();
    expect(packet.state.players[seat].hand_n).toBe(before.length + count);
    for (const card of drawn) expect(JSON.stringify(packet).includes(JSON.stringify(card.id))).toBe(false);
  }
}

test.describe("@interaction-live scalar answers", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires native scalar scenes");
  test.setTimeout(300_000);
  test.use({ actionTimeout: 20_000 });

  test("Minds Aglow takes bounded integer contributions before any private draw", async ({ browser }) => {
    await withGame(browser, "integer", async ({ pages, spectator, gameId }) => {
      const contributions = [["C", 2, 2], ["D", 0, 1], ["A", 1, 1], ["B", 1, 2]] as const;
      const hands = new Map<Seat, Card[]>();
      for (const [seat] of contributions) hands.set(seat, (await projectedPacket(pages[seat])).state.players[seat].hand);
      const accepted: { player: Seat; amount: number }[] = [];
      for (const [seat, amount, maximum] of contributions) {
        const payer = pages[seat];
        if (seat === "D") await reconnect(payer, gameId);
        const { decision } = await projectedPacket(payer);
        expect(decision.actor).toBe(seat);
        expect(decision.ctx.operation).toBe("mana_contribution_draw");
        expect(decision.ctx.contributions).toEqual(accepted);
        const choose = decision.legal_actions.find((row: { id: string }) => row.id === "choose");
        expect(choose.form.fields).toContainEqual(expect.objectContaining({
          name: "x", control: "integer", minimum: 0, maximum,
        }));
        for (const viewer of [spectator, ...Object.values(pages).filter(page => page !== payer)]) {
          const packet = await projectedPacket(viewer);
          expect(packet.decision ?? null).toBeNull();
          for (const [id, hand] of hands) expect(packet.state.players[id].hand_n).toBe(hand.length);
        }
        await payer.getByTestId("choice-x").fill(String(amount));
        const command = await submitOnce(payer, () => payer.getByTestId("submit-choice").press("Enter"), true);
        expect(command.choices).toEqual({ x: amount });
        accepted.push({ player: seat, amount });
      }
      await reconnect(spectator, gameId);
      for (const [seat, hand] of hands) {
        await privateDraws(pages[seat], seat, hand, 4, [spectator, pages[seat === "A" ? "B" : "A"]]);
      }
      expect((await projectedPacket(spectator)).state.stack).toEqual([]);
    });
  });

  test("Esper Sentinel accepts an explicit false from the opposing payer exactly once", async ({ browser }) => {
    await withGame(browser, "boolean", async ({ pages: { A, B, C, D }, spectator, gameId }) => {
      const prior = await projectedPacket(B);
      expect(prior.decision.actor).toBe("B");
      expect(prior.decision.ctx.payable).toBe(true);
      expect(prior.decision.ctx.cost.GENERIC).toBe(4);
      const hand = (await projectedPacket(A)).state.players.A.hand;
      for (const viewer of [A, C, D, spectator]) {
        expect((await projectedPacket(viewer)).decision ?? null).toBeNull();
        await expect(viewer.getByRole("radio", { name: "Decline", exact: true })).toHaveCount(0);
      }
      await reconnect(B, gameId);
      expect((await projectedPacket(B)).decision.id).toBe(prior.decision.id);
      const decline = B.getByRole("radio", { name: "Decline", exact: true });
      await decline.press("Space");
      await expect(decline).toBeChecked();
      const command = await submitOnce(B, () => B.getByTestId("submit-choice").press("Enter"), true);
      expect(command.choices).toEqual({ pay: false });
      await reconnect(A, gameId);
      await privateDraws(A, "A", hand, 1, [B, C, D, spectator]);
      expect((await projectedPacket(B)).state.players.B.mana).toEqual(prior.state.players.B.mana);
      const events = await publicEvents(spectator, gameId);
      expect(events.filter(row => row.id > prior.state.event && row.code === "card.draw" && row.actor === "A")).toHaveLength(1);
    });
  });
});
