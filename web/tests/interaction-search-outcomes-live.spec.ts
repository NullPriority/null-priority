import { expect, test, type Page } from "@playwright/test";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

const marker = "private-search-basic";
const outcomeCodes = new Set(["library.search", "library.shuffle"]);

async function history(page: Page, gameId: string, after = 0) {
  const events = await publicEvents(page, gameId);
  expect(JSON.stringify(events)).not.toMatch(/private-search-|library\.search\.private/);
  return events.filter(event => event.id > after && outcomeCodes.has(event.code));
}

async function privateToSearcher(page: Page, gameId: string) {
  const packet = await projectedPacket(page);
  expect(/private-search-|library\.search\.private/.test(JSON.stringify(packet))).toBe(false);
  await expect(page.getByTestId("choice-search_cards-" + marker)).toHaveCount(0);
  await history(page, gameId);
}

test.describe("@interaction-live search outcomes", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(260_000);
  test.use({ actionTimeout: 20_000 });

  for (const answer of ["decline", "find none", "empty library"] as const) {
    test("Path to Exile · " + answer, async ({ browser }) => {
      await withGame(browser, answer === "empty library" ? "search-empty" : "search-decline",
        async ({ pages: { A, B, C }, spectator, gameId }) => {
          const offer = C.getByTestId("contextual-decision");
          await expect(offer).toContainText("Search for a basic land?");
          await expect(offer).toContainText(/shuffle/i);
          const search = offer.getByTestId("decision-apply");
          await expect(search).toHaveText("Search");
          const decline = offer.getByTestId("decision-decline");
          await expect(decline).toHaveText("Decline");
          const before = (await projectedPacket(C)).state.players.C.lib_n;
          // The fixture shuffled while hiding the library before the spell.
          const cursor = (await history(spectator, gameId)).at(-1)?.id ?? 0;
          await privateToSearcher(C, gameId);
          const skip = answer === "decline";
          const choice = await submitOnce(C, () => (skip ? decline : search).press("Enter"), true);
          expect(choice.choices).toEqual({ choice: skip ? "decline" : "apply" });
          if (!skip) {
            await C.reload();
            const confirm = C.getByTestId("submit-choice");
            await expect(confirm).toHaveText("Find no card");
            const { decision } = await projectedPacket(C);
            expect(decision.kind).toBe("semantic.search");
            const field = decision.legal_actions[0].form.fields[0];
            expect(field.minimum).toBe(0);
            if (answer === "empty library") {
              expect(before).toBe(0);
              expect(field.options).toHaveLength(0);
            } else {
              expect(field.options).toContainEqual(expect.objectContaining({ value: marker }));
            }
            await Promise.all([A, B, spectator].map(viewer => privateToSearcher(viewer, gameId)));
            const response = await submitOnce(C, () => confirm.press("Enter"), true);
            expect(response.choices).toEqual({ search_cards: [] });
          }
          await expect(C.getByTestId("submit-choice")).toHaveCount(0);
          await spectator.reload();
          await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
          await privateToSearcher(spectator, gameId);
          const events = await history(spectator, gameId, cursor);
          expect(events.map(row => row.code)).toEqual(skip ? [] : ["library.search", "library.shuffle"]);
          if (!skip) {
            expect(events[0].summary).toContain("found 0");
            expect(events[1].summary).toMatch(/shuffled/i);
          }
          expect((await projectedPacket(spectator)).state.players.C.lib_n).toBe(before);
        });
    });
  }

  test("Demonic Tutor requires the only available card and keeps it private", async ({ browser }) => {
    await withGame(browser, "search-one", async ({ pages: { A, B }, spectator, gameId }) => {
      const confirm = A.getByTestId("submit-choice");
      const cursor = (await history(spectator, gameId)).at(-1)?.id ?? 0;
      const before = await projectedPacket(A);
      expect(before.state.players.A.lib_n).toBe(1);
      expect(before.decision.legal_actions[0].form.fields[0]).toMatchObject({ minimum: 1, maximum: 1 });
      await expect(confirm).not.toHaveText("Find no card");
      await privateToSearcher(B, gameId);
      await privateToSearcher(spectator, gameId);
      if (await confirm.isDisabled()) await A.getByTestId("choice-search_cards-" + marker).press("Enter");
      const response = await submitOnce(A, () => confirm.press("Enter"), true);
      expect(response.choices).toEqual({ search_cards: [marker] });
      await A.reload();
      await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      const after = await projectedPacket(A);
      expect(after.state.players.A.hand).toContainEqual(expect.objectContaining({ id: marker }));
      await privateToSearcher(spectator, gameId);
      expect((await history(spectator, gameId, cursor)).map(row => row.code)).toEqual(["library.search", "library.shuffle"]);
    });
  });
});
