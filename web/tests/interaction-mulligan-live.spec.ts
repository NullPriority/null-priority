import { expect, test, type Page } from "@playwright/test";
import { submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

async function declare(page: Page, action: "keep" | "mulligan", label?: string) {
  const button = page.getByTestId(`action-${action}`);
  await expect(button).toBeEnabled();
  if (label) await expect(button).toHaveText(label);
  expect((await projectedPacket(page)).decision.kind).toBe("mulligan.declare");
  const command = await submitOnce(page, () => button.press("Enter"), true);
  expect(command.action_id).toBe(action);
}

test.describe("@interaction-live multiplayer opening", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated server with native scenes");
  test.setTimeout(220_000);
  test.use({ actionTimeout: 20_000 });

  test("a free and a paid redraw leave one private bottom choice after keeping", async ({ browser }) => {
    await withGame(browser, "mulligan", async ({ pages: { A, B, C, D }, spectator, gameId }) => {
      await declare(A, "keep");
      await declare(B, "mulligan", "Free mulligan");
      await declare(C, "keep");
      await declare(D, "keep");
      await declare(B, "mulligan", "Mulligan to 6");
      await declare(B, "keep", "Keep 6");

      const form = B.locator("[data-meridian-hand-choice]");
      await expect(form).toBeVisible();
      const before = await projectedPacket(B);
      expect(before.decision).toMatchObject({ kind: "mulligan.bottom", actor: "B" });
      const hand: string[] = before.state.players.B.hand.map((card: { id: string }) => card.id);
      expect(hand).toHaveLength(7);
      const others = [A, C, D, spectator];
      for (const viewer of others) {
        const packet = await projectedPacket(viewer);
        expect(packet.decision ?? null).toBeNull();
        expect(packet.state.players.B.hand).toBeUndefined();
        expect(packet.state.players.B.hand_n).toBe(7);
        await expect(viewer.locator("[data-meridian-hand-choice]")).toHaveCount(0);
      }

      await B.reload();
      await expect(B.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      await expect(form).toBeVisible();
      expect((await projectedPacket(B)).decision.id).toBe(before.decision.id);
      const card = B.locator(`[data-fan-entry="${hand[0]}"]`);
      const confirm = form.getByTestId("submit-choice");
      await expect(confirm).toBeDisabled();
      await card.press("Enter");
      await expect(card).toHaveAttribute("aria-pressed", "true");
      await expect(form).toContainText("1/1");
      const command = await submitOnce(B, () => confirm.click(), true);
      expect(command.action_id).toBe("bottom");
      expect(command.choices).toEqual({ cards: [hand[0]] });
      const after = await projectedPacket(B);
      expect(after.state.players.B.hand.map((card: { id: string }) => card.id)).toEqual(hand.slice(1));
      for (const viewer of others) {
        const packet = await projectedPacket(viewer);
        expect(packet.state.players.B.hand).toBeUndefined();
        expect(packet.state.players.B.hand_n).toBe(6);
        expect(packet.state.players.B.lib_n).toBe(before.state.players.B.lib_n + 1);
        expect(JSON.stringify(packet).includes(JSON.stringify(hand[0]))).toBe(false);
      }
    });
  });
});
