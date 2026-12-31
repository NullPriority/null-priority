import { expect, test } from "@playwright/test";
import { projectedPacket } from "./support/playtest.ts";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";

test.describe("@interaction-live private surveil and optional graveyard return", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated server with native scenes");
  test.setTimeout(220_000);
  test.use({ actionTimeout: 16_000 });

  test("keep the top card private until movement and return one land tapped", async ({ browser }) => {
    await withGame(browser, "surveil", async ({ pages: { A, B }, spectator, gameId }) => {
      const top = (await projectedPacket(A)).decision.legal_actions[0].form.fields[0].options[0].value;
      const destination = A.getByRole("form", { name: "Surveil" }).getByRole("button", { name: "Graveyard" });
      await expect(destination).toBeVisible();
      for (const viewer of [B, spectator]) {
        const packet = await projectedPacket(viewer);
        expect(packet.decision ?? null).toBeNull();
        for (const data of [packet, await publicEvents(viewer, gameId)]) {
          expect(JSON.stringify(data).includes(top)).toBe(false);
          expect(JSON.stringify(data).includes("Forest")).toBe(false);
        }
        await expect(viewer.getByText("Basic Land — Forest", { exact: true })).toHaveCount(0);
        await expect(viewer.getByRole("form", { name: "Surveil" })).toHaveCount(0);
      }
      await expect(A.getByRole("form", { name: "Surveil" })).toContainText("Forest");
      const confirm = A.getByTestId("submit-choice");
      const surveil = await submitOnce(A, () => destination.press("Enter"));
      expect(surveil.choices).toEqual({ cards: { top: [], graveyard: [top] } });
      const select = A.getByTestId("choice-card");
      await expect(select).toBeVisible();
      const after = await projectedPacket(A);
      const forest = after.state.players.A.gy.find((card: { n: string }) => card.n === "Forest");
      expect(forest).toBeTruthy();
      const dock = A.getByTestId("adaptive-decision").locator("dialog");
      await expect.poll(() => dock.evaluate(element =>
        element.clientWidth < innerWidth / 2 && element.scrollWidth <= element.clientWidth + 1,
      )).toBe(true);
      await select.selectOption(forest.id);
      const returned = await submitOnce(A, () => confirm.press("Enter"));
      expect(returned.choices).toEqual({ card: forest.id });
      await A.reload();
      await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      for (const viewer of [A, B, spectator]) {
        const { bf } = (await projectedPacket(viewer)).state.players.A;
        const land = bf.find((card: { n: string }) => card.n === "Forest");
        expect(land?.tap).toBe(1);
        await expect(viewer.locator('[data-card-ref="' + land.id + '"][data-tapped="true"]').first()).toBeVisible();
      }
    });
  });
});
