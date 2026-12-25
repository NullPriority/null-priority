import { expect, test, type Page } from "@playwright/test";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

test.use({ actionTimeout: 45_000, screenshot: "off", trace: "off" });

async function assertPrivateSearch(page: Page, gameId: string) {
  const visible = JSON.stringify([
    await projectedPacket(page), await publicEvents(page, gameId),
    await page.locator(".game-shell").innerText(),
  ]);
  expect(/overflow-choice-|Wastes|library\.search\.private/.test(visible),
    "Private library contents reached a different principal").toBe(false);
  await expect(page.locator("[data-library-picker]")).toHaveCount(0);
}

test.describe("@interaction-live large private searches", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(420_000);

  for (const count of [512, 2000]) {
    test("keyboard search preserves the last issued identity among " + count + " identical cards", async ({ browser }) => {
      await withGame(browser, count === 512 ? "overflow" : "overflow-2000", async ({ pages: { A, B, C, D }, spectator, gameId }) => {
        const packet = await projectedPacket(A);
        expect(packet.decision.kind).toBe("semantic.search");
        expect(packet.state.players.A.lib_n).toBe(count);
        const form = packet.decision.legal_actions[0].form;
        const field = form.fields.find((row: { name: string }) => row.name === "search_cards");
        expect(field.control).toBe("refs");
        expect(field.minimum).toBe(1);
        expect(field.maximum).toBe(1);
        const ids = field.options.map((row: { value: string }) => row.value);
        expect(ids.length).toBe(count);
        expect(new Set(ids).size).toBe(count);
        const lastId = ids[count - 1];
        const before = (await publicEvents(spectator, gameId)).at(-1)?.id ?? 0;
        for (const viewer of [B, C, D, spectator]) await assertPrivateSearch(viewer, gameId);

        const search = A.getByRole("searchbox", { name: "Filter cards by name" });
        await search.press("ArrowDown");
        const first = A.getByTestId("choice-search_cards-" + ids[0]);
        const last = A.getByTestId("choice-search_cards-" + lastId);
        await expect(first).toBeFocused();
        await first.press("End");
        await expect(last).toBeFocused();
        await expect(last).toBeInViewport();
        await expect(last).toHaveAccessibleName(new RegExp("Copy " + count + " of " + count));
        await last.press("Space");
        await expect(last).toHaveAttribute("aria-pressed", "true");

        await search.fill("does not match");
        await expect(A.getByText("No matching cards", { exact: true })).toBeVisible();
        await A.setViewportSize({ width: 1024, height: 520 });
        await search.fill("Wastes");
        await expect(last).toHaveAttribute("aria-pressed", "true");
        await expect(first).toHaveAttribute("aria-pressed", "false");
        await assertPrivateSearch(spectator, gameId);
        const confirm = A.getByTestId("submit-choice");
        await expect(confirm).toBeInViewport();
        const command = await submitOnce(A, () => confirm.press("Enter"), true);
        expect(command.action_id).toBe("choose");
        expect(JSON.stringify(command.choices) === JSON.stringify({ search_cards: [lastId] }),
          "The selected copy's exact ID was submitted once").toBe(true);

        await A.reload();
        await spectator.reload();
        for (const page of [A, spectator]) await expect(page.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
        const after = (await projectedPacket(A)).state.players.A;
        expect(after.lib_n).toBe(count - 1);
        const found = after.hand.filter((card: { id: string }) => ids.includes(card.id));
        expect(found.length === 1 && found[0].id === lastId, "The chosen copy reached its owner's hand").toBe(true);
        for (const viewer of [B, C, D, spectator]) await assertPrivateSearch(viewer, gameId);
        const history = (await publicEvents(spectator, gameId)).filter(row => row.id > before && row.code.startsWith("library."));
        expect(history.map(row => row.code)).toEqual(["library.search", "library.shuffle"]);
      });
    });
  }
});
