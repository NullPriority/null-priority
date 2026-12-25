import { expect, test } from "@playwright/test";
import { openResults, publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

test.describe("@interaction-live tied dice", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated server with native scenes");
  test.setTimeout(270_000);
  test.use({ actionTimeout: 20_000 });

  test("keep the second 17 before paying to change the retained result", async ({ browser }) => {
    await withGame(browser, "ignored", async ({ pages: { A, B }, spectator, gameId }) => {
      const rolls = async () => (await publicEvents(spectator, gameId)).filter(event => event.code === "die.roll");
      for (const [value, prompt] of [
        ["die:2", "Dice rolled in order: 17, 17"],
        ["NIGHT-SHIFT:die:1:+1", "Retained die results: 17"],
      ] as const) {
        await expect.poll(async () => (await projectedPacket(A)).decision?.ctx?.prompt).toContain(prompt);
        const { decision } = await projectedPacket(A);
        const options = decision.legal_actions[0].form.fields[0].options;
        if (value === "die:2") {
          expect(options.map((option: { value: string }) => option.value)).toEqual(["die:1", "die:2"]);
        }
        for (const other of [B, spectator]) {
          expect((await projectedPacket(other)).decision ?? null).toBeNull();
          await expect(other.getByTestId("choice-choice")).toHaveCount(0);
        }
        expect(await rolls()).toHaveLength(0);
        const selector = A.getByTestId("choice-choice");
        if (await selector.evaluate(node => node.tagName === "SELECT")) {
          await selector.selectOption(value);
        } else {
          const label = options.find((option: { value: string }) => option.value === value).label;
          await selector.click();
          await A.getByRole("option", { name: label, exact: true }).click();
        }
        const command = await submitOnce(A, () => A.getByTestId("submit-choice").press("Enter"), true);
        expect(command.choices).toEqual({ choice: value });
        await expect.poll(async () => (await projectedPacket(A)).decision?.id).not.toBe(decision.id);
        if (value === "die:2") {
          await A.reload();
          await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
        }
      }
      const events = await rolls();
      expect(events).toHaveLength(1);
      expect(events[0].result_v1).toMatchObject({ kind: "die", sides: 20, effective: 18, stage: "committed" });
      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      const tray = await openResults(spectator);
      await expect(tray).toContainText("17 + 1 = 18");
      await expect(tray).toContainText("Paid 1 life for +1");
      expect(await rolls()).toEqual(events);
    });
  });
});
