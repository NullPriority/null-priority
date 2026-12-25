import { expect, test, type Page } from "@playwright/test";
import { projectedPacket } from "./support/playtest.ts";
import { submitOnce, withGame } from "./support/liveInteractions.ts";

type Option = { id: string; label: string; decline: boolean };

async function selectReplacement(page: Page, option: Option) {
  const field = page.getByTestId("choice-replacement");
  if (await field.evaluate(node => node.tagName === "SELECT")) {
    await field.selectOption(option.id);
  } else {
    await field.click();
    await page.getByRole("option", { name: option.label, exact: true }).click();
  }
}

test.describe("@interaction-live ordered graveyard pair", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated server with native scenes");
  test.setTimeout(220_000);
  test.use({ actionTimeout: 20_000 });

  for (const decline of [false, true]) {
    test(decline ? "declining after selection removes both exile costs" :
      "the first graveyard card supplies the copy and the second supplies power", async ({ browser }) => {
      await withGame(browser, "grave-pair", async ({ pages: { A, B }, spectator, gameId }) => {
        const { decision } = await projectedPacket(A);
        const options: Option[] = decision.ctx.options;
        const apply = options.find(option => !option.decline)!;
        const skip = options.find(option => option.decline)!;
        const refs = decision.ctx.object_choices[apply.id].legal_refs;
        expect([...refs].sort()).toEqual(["GRAVE-COPY", "GRAVE-POWER", "GRAVE-SPARE"]);
        for (const viewer of [A, B, spectator]) {
          const packet = await projectedPacket(viewer);
          expect(JSON.stringify(packet).includes("HIDDEN-COPY")).toBe(false);
          if (viewer !== A) expect(packet.decision ?? null).toBeNull();
        }
        await selectReplacement(A, apply);
        const form = A.getByTestId("contextual-decision");
        const power = form.getByTestId("choice-replacement_objects-GRAVE-POWER");
        const copy = form.getByTestId("choice-replacement_objects-GRAVE-COPY");
        await power.check();
        await copy.check();
        const rows = form.locator(".choice-order li");
        await expect(rows).toHaveCount(2);
        await rows.last().getByRole("button", { name: /earlier/i }).press("Enter");
        await expect(rows.first()).toContainText("Trial Rising Husk");
        await expect(rows.last()).toContainText("Trial Grave Tally");
        if (decline) {
          await selectReplacement(A, skip);
          await expect(copy).toHaveCount(0);
          await expect(rows).toHaveCount(0);
        }
        const answer = await submitOnce(A, () => A.getByTestId("submit-choice").press("Enter"), true);
        expect(answer.choices).toEqual(decline ? { replacement: skip.id } : {
          replacement: apply.id, replacement_objects: ["GRAVE-COPY", "GRAVE-POWER"],
        });
        await A.reload();
        await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
        for (const viewer of [A, B, spectator]) {
          const { players } = (await projectedPacket(viewer)).state;
          if (decline) {
            expect(players.B.ex).toEqual([]);
            expect(players.C.ex).toEqual([]);
            expect(players.B.gy).toContainEqual(expect.objectContaining({ id: "GRAVE-COPY" }));
            expect(players.C.gy).toContainEqual(expect.objectContaining({ id: "GRAVE-POWER" }));
            expect(players.A.gy).toContainEqual(expect.objectContaining({ n: "Trial Mire Echo" }));
          } else {
            expect(players.B.ex).toMatchObject([{ id: "GRAVE-COPY" }]);
            expect(players.C.ex).toMatchObject([{ id: "GRAVE-POWER" }]);
            expect(players.A.bf).toMatchObject([{ n: "Trial Rising Husk", ctr: { "+1/+1": 3 } }]);
          }
          expect(players.A.gy).toContainEqual(expect.objectContaining({ id: "GRAVE-SPARE" }));
        }
      });
    });
  }
});
