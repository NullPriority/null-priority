import { expect, test, type Page } from "@playwright/test";
import { projectedPacket } from "./support/playtest.ts";
import { captureResult, openResults, publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";

const reveal = "vault11.votes.revealed";
const choices = ["B91", "C91", "D91"];

async function ballot(page: Page, pick: string | null, retry = false) {
  const issued = (await projectedPacket(page)).decision;
  expect(issued.ctx.secret_vote).toBe(true);
  expect(issued.legal_actions[0].choice_schema.legal_refs).toEqual(choices);
  if (pick) {
    const option = page.getByTestId("choice-creature-" + pick);
    await option.press("Space");
    await expect(option).toBeChecked();
  }
  const command = await submitOnce(page, () => page.getByTestId("submit-choice").press("Enter"), retry);
  expect(command.choices).toEqual({ creature: pick ? [pick] : [] });
}

test.describe("@interaction-live Vault 11 secret creature ballot", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(300_000);

  test("hidden votes, abstention, collective tie and authorized recovery", async ({ browser }) => {
    await withGame(browser, "vault", async ({ pages, spectator, gameId }) => {
      await ballot(pages.A, "B91");
      await ballot(pages.B, null);
      await ballot(pages.C, "C91");
      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      await expect(spectator.getByTestId("submit-choice")).toHaveCount(0);
      // All three refs are public board objects. Only their linkage to a
      // voter is secret. Before reveal neither history nor activity may name a pick.
      for (const page of [spectator, pages.D]) {
        const packet = await projectedPacket(page);
        if (page === spectator) expect(Boolean(packet.decision)).toBe(false);
        else expect(packet.decision.ctx.secret_vote).toBe(true);
        const history = await publicEvents(page, gameId);
        expect(JSON.stringify([history, packet.events])).not.toMatch(/B91|C91|vault11\.votes\.revealed/);
        expect(JSON.stringify(packet)).not.toMatch(/"(ballots|responses|winners|tally|vote_commitments)":/);
        await expect(page.getByText("Secret vote revealed", { exact: true })).toHaveCount(0);
      }
      await ballot(pages.D, null, true);
      const results = (await publicEvents(spectator, gameId)).filter(event => event.code === reveal);
      expect(results).toHaveLength(1);
      expect(results[0].result_v1).toMatchObject({
        kind: "secret_vote", ballots: [["A", "B91"], ["B", null], ["C", "C91"], ["D", null]],
        tally: { B91: 1, C91: 1 }, winners: ["B91", "C91"], outcome: "destroy_winners",
      });
      const { players } = (await projectedPacket(spectator)).state;
      expect(players.B.bf ?? []).toHaveLength(0);
      expect(players.C.bf ?? []).toHaveLength(0);
      expect(players.D.bf).toContainEqual(expect.objectContaining({ id: "D91" }));
      await pages.A.reload();
      for (const viewer of [spectator, pages.A]) {
        const tray = await openResults(viewer);
        await expect(tray).toContainText("Secret vote revealed");
        await tray.locator("summary").press("Enter");
        await expect(tray).toContainText("B91");
        await expect(tray).toContainText("C91");
        await expect(tray).toContainText("Abstained");
        if (viewer === spectator) await captureResult(viewer, "secret-vote");
      }
    });
  });
});
