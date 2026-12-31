import { expect, test, type Page } from "@playwright/test";
import { projectedPacket } from "./support/playtest.ts";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";

async function treasures(viewer: Page) {
  const { players } = (await projectedPacket(viewer)).state;
  return ["A", "B", "C", "D"].map(seat =>
    players[seat].bf.filter((card: { n: string }) => card.n === "Treasure Token").length);
}

test.describe("@interaction-live ordered public offers", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated server with native scenes");
  test.setTimeout(270_000);
  test.use({ actionTimeout: 20_000 });

  test("Tempting Contract waits for every opponent and rewards creators after replacements", async ({ browser }) => {
    await withGame(browser, "contract", async ({ pages, spectator, gameId }) => {
      const previous: { player: string; choice: string }[] = [];
      for (const [seat, choice] of [["B", "accept"], ["C", "decline"], ["D", "accept"]] as const) {
        const actor = pages[seat];
        if (seat === "D") await actor.reload();
        const form = actor.getByTestId("contextual-decision");
        await expect(form).toBeVisible();
        await expect(form.getByTestId("decision-accept")).toHaveText("Accept");
        await expect(form.getByTestId("decision-decline")).toHaveText("Decline");
        await expect(form).toContainText("Treasure");
        const { decision } = await projectedPacket(actor);
        expect(decision.actor).toBe(seat);
        expect(decision.ctx.previous_choices).toEqual(previous);
        const earlier = form.getByRole("group", { name: "Earlier choices" });
        if (seat !== "B") await expect(earlier).toContainText("Seat B · Accepted");
        if (seat === "D") await expect(earlier).toContainText("Seat C · Declined");
        for (const other of [...Object.values(pages), spectator]) {
          if (other !== actor) {
            expect((await projectedPacket(other)).decision ?? null).toBeNull();
            await expect(other.getByTestId("decision-accept")).toHaveCount(0);
          }
        }
        expect(await treasures(spectator)).toEqual([0, 0, 0, 0]);
        const command = await submitOnce(actor, () => form.getByTestId("decision-" + choice).press("Enter"), true);
        expect(command.choices).toEqual({ choice });
        previous.push({ player: seat, choice });
      }
      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      // Parallel Lives doubles B's token. Only B and D accepted, so A gets two.
      for (const viewer of [pages.A, pages.C, spectator]) expect(await treasures(viewer)).toEqual([2, 2, 0, 1]);
      const events = await publicEvents(spectator, gameId);
      expect(events.some(event => event.code === "token.create")).toBe(true);
    });
  });
});
