import { test, expect, type Page } from "@playwright/test";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

// A public exile row can have a reference. No public pile or chooser
// descriptor may associate that reference with either hidden pile.
async function assertCountsOnly(page: Page, gameId: string, memberRefs: string[]) {
  const packet = await projectedPacket(page);
  const player = packet.state.players.A;
  expect(player.exile_piles).toHaveLength(2);
  for (const pile of player.exile_piles) {
    expect(pile.face_down_count).toBe(2);
    expect(pile.hidden_face_down_count).toBe(2);
    expect(pile.visible_face_down_cards).toHaveLength(0);
  }
  const history = await publicEvents(page, gameId);
  const data = JSON.stringify([player.exile_piles, packet.decision, packet.events, history]);
  expect(memberRefs.some(ref => data.includes(JSON.stringify(ref))), "No public pile membership").toBe(false);
  expect(/source_object_id|source_logical_object_id|fixture-private-pile|pre_rng_state|random_receipt_digest/.test(data),
    "No private provenance or random receipt").toBe(false);
  return history;
}

test("@interaction-live equally sized face-down exile piles stay private through selection and reload", async ({ browser }) => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(240_000);
  await withGame(browser, "pile", async ({ pages, spectator, gameId }) => {
    const owner = await projectedPacket(pages.A);
    const members: string[] = owner.state.players.A.exile_piles.flatMap(
      (pile: { visible_face_down_cards: string[] }) => pile.visible_face_down_cards,
    );
    expect(new Set(members).size).toBe(4);
    for (const page of [pages.B, spectator]) {
      const rows = await assertCountsOnly(page, gameId, members);
      expect(rows.some(event => event.code === "exile.pile_chosen")).toBe(false);
    }
    await expect(spectator.getByTestId("choice-pile_id")).toHaveCount(0);
    await spectator.getByTestId("table-facts").click();
    const panel = spectator.getByRole("dialog", { name: "Table status" });
    await expect(panel).toContainText("Exile pile 1 · 0 face up · 2 face down");
    await expect(panel).toContainText("Exile pile 2 · 0 face up · 2 face down");
    await panel.getByRole("button", { name: "Close table status" }).click();

    const { decision } = await projectedPacket(pages.B);
    expect(decision.kind).toBe("exile.pile_choice");
    const selection = pages.B.getByTestId("choice-pile_id");
    const options = selection.locator("option").filter({ hasText: /2 face down/ });
    await expect(options).toHaveCount(2);
    expect(new Set(await options.allTextContents()).size).toBe(2);
    const option = decision.ctx.piles[1].option_id;
    expect(option).toBe("pile-option-2");
    await selection.selectOption(option);
    const command = await submitOnce(pages.B, () => pages.B.getByTestId("submit-choice").press("Enter"), true);
    expect(command.choices).toEqual({ pile_id: option });
    for (const page of [pages.B, spectator]) {
      await page.reload();
      await expect(page.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      const history = await assertCountsOnly(page, gameId, members);
      expect(history.filter(row => row.code === "exile.pile_random_selected")).toHaveLength(1);
      expect(history.filter(row => row.code === "exile.pile_chosen")).toHaveLength(1);
      await expect(page.getByTestId("choice-pile_id")).toHaveCount(0);
    }
  });
});
