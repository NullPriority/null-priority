import { expect, test } from "@playwright/test";
import { projectedPacket } from "./support/playtest.ts";
import { submitOnce, withGame } from "./support/liveInteractions.ts";

type Damage = { event_id: string; amount: number };

test.describe("@interaction-live damage prevention", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated server with native scenes");
  test.setTimeout(220_000);
  test.use({ actionTimeout: 20_000 });

  test("B divides two shields across simultaneous hits and takes one damage", async ({ browser }) => {
    await withGame(browser, "prevention", async ({ pages: { A, B, C, D }, spectator, gameId }) => {
      const order = B.getByTestId("choice-replacement");
      const submit = B.getByTestId("submit-choice");
      const amount = (hit: Damage) => B.getByTestId("choice-prevention_allocation-" + hit.event_id.replace(/[^A-Za-z0-9_-]/g, "-"));
      await expect(order).toBeVisible();
      const initial = (await projectedPacket(B)).decision;
      expect(initial).toMatchObject({ kind: "replacement.order", actor: "B" });
      const [small, large] = initial.legal_actions[0].form.fields[0].options
        .map((option: { value: string }) => option.value);
      const hits: Damage[] = initial.ctx.prevention_allocations[large].events;
      expect(hits.map(hit => hit.amount)).toEqual([3, 3]);
      await order.selectOption(small);
      await amount(hits[0]).fill("1");
      await amount(hits[1]).fill("1");
      await expect(B.getByTestId("contextual-decision")).toContainText("2 of 2 assigned");
      for (const viewer of [A, C, D, spectator]) {
        const packet = await projectedPacket(viewer);
        expect(packet.decision ?? null).toBeNull();
        expect(packet.state.players.B.life).toBe(40);
        await expect(viewer.getByTestId("choice-replacement")).toHaveCount(0);
        await expect(viewer.getByTestId(/^choice-prevention_allocation-/)).toHaveCount(0);
      }
      await order.selectOption(large);
      for (const hit of hits) await expect(amount(hit)).toHaveValue(/^(0)?$/);
      await amount(hits[0]).fill("1");
      await amount(hits[1]).fill("1");
      await submit.press("Enter");
      await expect(B.getByTestId("contextual-decision").getByRole("alert")).toBeVisible();

      await B.reload();
      await expect(order).toBeVisible();
      expect((await projectedPacket(B)).decision.id).toBe(initial.id);
      await order.selectOption(large);
      await amount(hits[0]).fill("1");
      await amount(hits[1]).fill("2");
      await expect(B.getByTestId("contextual-decision")).toContainText("3 of 3 assigned");
      const first = await submitOnce(B, () => submit.press("Enter"), true);
      expect(first.choices).toEqual({
        replacement: large, prevention_allocation: { [hits[0].event_id]: 1, [hits[1].event_id]: 2 },
      });

      await expect(order.locator("option").filter({ hasText: "Prevent the next 3 damage" })).toHaveCount(0);
      const pending = await projectedPacket(B);
      expect(pending.state.players.B.life).toBe(40);
      const remaining = pending.decision.ctx.prevention_allocations;
      expect(Object.keys(remaining)).toEqual([small]);
      const next: Damage[] = remaining[small].events;
      expect(next.map(hit => hit.amount)).toEqual([2, 1]);
      await order.selectOption(small);
      for (const hit of next) await amount(hit).fill("1");
      const second = await submitOnce(B, () => submit.press("Enter"), true);
      expect(second.choices).toEqual({
        replacement: small, prevention_allocation: { [next[0].event_id]: 1, [next[1].event_id]: 1 },
      });
      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      for (const viewer of [A, B, C, D, spectator]) {
        expect((await projectedPacket(viewer)).state.players.B.life).toBe(39);
        await expect(viewer.getByTestId(/^choice-prevention_allocation-/)).toHaveCount(0);
      }
    });
  });
});
