import { expect, test, type Page } from "@playwright/test";
import { projectedPacket } from "./support/playtest.ts";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";

async function submit(page: Page) {
  return (await submitOnce(page, () => page.getByTestId("submit-choice").press("Enter"), true)).choices;
}

test.describe("@interaction-live public library piles", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated server with native scenes");
  test.setTimeout(250_000);
  test.use({ actionTimeout: 20_000 });

  for (const size of [0, 5, 3]) {
    test(`Fact or Fiction keeps both piles selectable at ${size}/${5 - size}`, async ({ browser }) => {
      await withGame(browser, "public-piles", async ({ pages: { A, C }, spectator, gameId }) => {
        const hidden = "hidden-pile-neighbor";
        const pileDecision = (await projectedPacket(A)).decision;
        expect(pileDecision.ctx.stage).toBe("choose_opponent");
        const objects: { id: string; name: string }[] = pileDecision.ctx.objects;
        const refs = objects.map(card => card.id);
        expect(new Set(refs).size).toBe(5);
        await A.locator('[data-seat-target="C"]').press("Enter");
        expect(await submit(A)).toEqual({ opponent: "C" });
        const form = C.getByTestId("contextual-decision");
        await expect(form).toBeVisible();
        for (const viewer of [A, spectator]) {
          const packet = await projectedPacket(viewer);
          expect(packet.decision ?? null).toBeNull();
          expect(JSON.stringify(packet).includes(hidden)).toBe(false);
        }
        const first = refs.slice(0, size);
        const second = refs.slice(size);
        for (const ref of second) await form.getByTestId("choice-piles-" + ref).selectOption("second");
        expect(await submit(C)).toEqual({ piles: { first, second } });

        await A.reload();
        const selector = A.getByTestId("choice-pile");
        await expect(selector).toBeVisible();
        const choose = (await projectedPacket(A)).decision;
        expect(choose.ctx.piles).toEqual({ first, second });
        const chosen = size === 5 ? "second" : "first";
        if (size !== 3) await expect(A.getByTestId("contextual-decision")).toContainText(/empty/i);
        await selector.selectOption(chosen);
        expect(await submit(A)).toEqual({ pile: chosen });

        const toHand = chosen === "first" ? first : second;
        const remaining = chosen === "first" ? second : first;
        const rows = A.getByTestId("contextual-decision").locator(".choice-order li");
        await expect(rows).toHaveCount(remaining.length);
        const original = (await projectedPacket(A)).decision.legal_actions[0].form.fields[0].options
          .map((option: { value: string }) => option.value);
        expect([...original].sort()).toEqual([...remaining].sort());
        await rows.first().getByRole("button", { name: /later/i }).press("Enter");
        const topFirst = [original[1], original[0], ...original.slice(2)];
        expect(await submit(A)).toEqual({ graveyard_order: topFirst });

        await spectator.reload();
        await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
        const owner = (await projectedPacket(A)).state.players.A;
        expect(owner.hand.map((card: { id: string }) => card.id).filter((ref: string) => refs.includes(ref)).sort())
          .toEqual([...toHand].sort());
        for (const viewer of [A, C, spectator]) {
          const packet = await projectedPacket(viewer);
          expect(JSON.stringify(packet).includes(hidden)).toBe(false);
          const player = packet.state.players.A;
          expect(player.lib_n).toBe(1);
          expect(player.gy.map((card: { id: string }) => card.id).reverse().slice(1)).toEqual(topFirst);
        }
        const history = await publicEvents(spectator, gameId);
        expect(history.filter(row => row.code === "library.piles.divide")).toHaveLength(1);
        expect(JSON.stringify(history).includes(hidden)).toBe(false);
      });
    });
  }
});
