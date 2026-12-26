import { expect, test, type Page } from "@playwright/test";
import { projectedPacket } from "./support/playtest.ts";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";

const marker = "controlled-library-result";

async function assertPrivate(page: Page, gameId: string) {
  const packet = await projectedPacket(page);
  expect(packet.decision ?? null).toBeNull();
  expect(JSON.stringify([packet, await publicEvents(page, gameId)]).includes(marker)).toBe(false);
  await expect(page.getByTestId("choice-search_cards-" + marker)).toHaveCount(0);
  await expect(page.getByTestId("choice-choice")).toHaveCount(0);
}

test.describe("@interaction-live delegated library election", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated server with native scenes");
  test.setTimeout(240_000);
  test.use({ actionTimeout: 20_000 });

  test("the search controller may elect another Agent to receive the exile play permission", async ({ browser }) => {
    await withGame(browser, "search-election", async ({ pages: { A, B, C, D }, spectator, gameId }) => {
      const search = await projectedPacket(B);
      expect(search.principal).toBe("pilot:B");
      expect(search.decision.kind).toBe("semantic.search");
      expect(search.decision.actor).toBe("A");
      expect((await projectedPacket(A)).decision ?? null).toBeNull();
      for (const viewer of [C, D, spectator]) await assertPrivate(viewer, gameId);
      const form = B.getByTestId("contextual-decision");
      await form.getByRole("searchbox", { name: "Filter cards by name" }).fill("Archon");
      await B.getByTestId("choice-search_cards-" + marker).press("Enter");
      const submit = () => B.getByTestId("submit-choice").press("Enter");
      const selection = await submitOnce(B, submit, true);
      expect(selection.choices).toEqual({ search_cards: [marker] });

      const election = B.getByTestId("choice-choice");
      await expect(election).toBeVisible();
      await B.reload();
      await expect(election).toBeVisible();
      const pending = await projectedPacket(B);
      expect(pending.decision.kind).toBe("search.exile_replacement");
      expect(pending.decision.actor).toBe("A");
      expect(pending.decision.ctx.found_card).toBe(marker);
      for (const viewer of [C, D, spectator]) await assertPrivate(viewer, gameId);
      expect((await projectedPacket(A)).decision ?? null).toBeNull();
      await expect(election.locator("option")).toHaveCount(2);
      for (const seat of ["B", "C"]) {
        await expect(election).toContainText("Opposition Agent · Seat " + seat);
      }
      const source = pending.state.players.C.bf.find((card: { n: string }) => card.n === "Opposition Agent");
      await election.selectOption(source.id);
      const answer = await submitOnce(B, submit, true);
      expect(answer.choices).toEqual({ choice: source.id });
      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      const visible = (await projectedPacket(spectator)).state.players.A.ex;
      expect(visible).toContainEqual(expect.objectContaining({ id: marker, n: "Archon's Glory" }));
      const history = await publicEvents(spectator, gameId);
      expect(history.filter(row => row.code === "library.search.found_exiled")).toHaveLength(1);
      for (const player of [A, B]) {
        const pass = player.getByTestId("action-pass");
        await expect(pass).toBeEnabled();
        const { decision } = await projectedPacket(player);
        expect(decision.legal_actions.some((row: { id: string }) => row.id === "cast:" + marker)).toBe(false);
        await submitOnce(player, () => pass.click());
      }
      await C.reload();
      await expect(C.getByTestId("action-pass")).toBeEnabled();
      const { decision } = await projectedPacket(C);
      expect(decision.legal_actions.some((row: { id: string }) => row.id === "cast:" + marker)).toBe(true);
    });
  });
});
