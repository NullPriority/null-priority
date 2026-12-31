import { expect, test } from "@playwright/test";
import { projectedPacket } from "./support/playtest.ts";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";

test.describe("@interaction-live library ordering", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated server with native scenes");
  test.setTimeout(220_000);
  test.use({ actionTimeout: 20_000 });

  test("Abundance orders the revealed remainder before the second draw", async ({ browser }) => {
    await withGame(browser, "library-order", async ({ pages: { A, B }, spectator, gameId }) => {
      const before = await projectedPacket(A);
      expect(before.decision.kind).toBe("draw.library_kind");
      const historyStart = (await publicEvents(spectator, gameId)).length;
      const hiddenTail = "A-public-prefix-0";
      const submit = () => A.getByTestId("submit-choice").press("Enter");
      await A.getByTestId("choice-category").selectOption("land");
      const category = await submitOnce(A, submit, true);
      expect(category.choices).toEqual({ category: "land" });

      const pending = await projectedPacket(A);
      expect(pending.decision.kind).toBe("draw.library_bottom");
      const [first, second] = pending.decision.ctx.options;
      expect([first.name, second.name]).toEqual(["Reach Through Mists", "Divination"]);
      expect(pending.state.players.A.hand.at(-1).n).toBe("Island");
      for (const viewer of [B, spectator]) {
        const packet = await projectedPacket(viewer);
        expect(packet.decision ?? null).toBeNull();
        const history = (await publicEvents(viewer, gameId)).slice(historyStart);
        expect(history.filter(row => row.code === "library.reveal")).toHaveLength(1);
        expect(JSON.stringify([packet, history]).includes(hiddenTail)).toBe(false);
      }

      await A.reload();
      const form = A.getByTestId("contextual-decision");
      await expect(form).toContainText(/bottom to top/i);
      const rows = form.locator(".choice-order li");
      await expect(rows).toHaveCount(2);
      await expect(rows.first()).toContainText(first.name);
      await expect(rows.last()).toContainText(second.name);
      await rows.last().getByRole("button", { name: /earlier/i }).press("Enter");
      await expect(rows.first()).toContainText(second.name);
      const order = await submitOnce(A, submit, true);
      expect(order.choices).toEqual({ order: [second.id, first.id] });
      expect((await projectedPacket(A)).decision.kind).toBe("draw.replacement");
      await A.getByTestId("choice-choice").selectOption("draw");
      const draw = await submitOnce(A, submit, true);
      expect(draw.choices).toEqual({ choice: "draw" });

      await A.reload();
      await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      const hand = (await projectedPacket(A)).state.players.A.hand;
      expect(hand.at(-1)).toMatchObject({ id: hiddenTail, n: "Plains" });
      const events = (await publicEvents(spectator, gameId)).slice(historyStart);
      expect(events.filter(row => ["library.reveal", "library.revealed_remainder_bottom", "card.draw"]
        .includes(row.code)).map(row => row.code)).toEqual(["library.reveal", "library.revealed_remainder_bottom", "card.draw"]);
      expect(JSON.stringify([await projectedPacket(spectator), events]).includes(hiddenTail)).toBe(false);
    });
  });
});
