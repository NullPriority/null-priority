import { expect, test } from "@playwright/test";
import { projectedPacket } from "./support/playtest.ts";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";

test.describe("@interaction-live non-target permanent roles", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated server with native scenes");
  test.setTimeout(240_000);
  test.use({ actionTimeout: 20_000 });

  for (const scene of ["roles", "foreign-roles"] as const) {
    const foreign = scene === "foreign-roles";
    test(foreign ? "Tragic Arrogance keeps an opposing hexproof creature" :
      "Cataclysm keeps one Myr twice and skips the absent enchantment", async ({ browser }) => {
      await withGame(browser, scene, async ({ pages, spectator, gameId }) => {
        const actor = pages.A;
        const affected = foreign ? "B" : "A";
        const myr = affected + "92", other = affected + "93", last = affected + "94";
        const selected = foreign ? other : myr;
        const form = actor.getByTestId("adaptive-decision");
        const previous: { affected: string; category: string; permanent: string }[] = [];
        for (const [category, permanent, name] of [
          ["artifact", myr, "Darksteel Myr"],
          ["creature", selected, foreign ? "Gladecover Scout" : "Darksteel Myr"],
          [foreign ? "enchantment" : "land", last, foreign ? "Omen of the Sea" : "Forest"],
        ] as const) {
          await expect(form).toContainText("Choose one " + category, { timeout: 30_000 });
          const { decision } = await projectedPacket(actor);
          expect(decision.ctx).toMatchObject({ affected, category, prior_public_choices: previous });
          const options = decision.legal_actions[0].form.fields[0].options;
          expect(options.map((option: { value: string }) => option.value).sort())
            .toEqual(category === "creature" ? [myr, other] : [permanent]);
          const prior = form.getByRole("group", { name: "Prior selections" });
          if (previous.length) await expect(prior).toContainText("Darksteel Myr");
          if (previous.length === 2) {
            await expect(prior).toContainText("creature");
            if (foreign) await expect(prior).toContainText("Gladecover Scout");
            else await expect(prior).toHaveText(/Darksteel Myr[\s\S]*Darksteel Myr/);
          }
          for (const viewer of [pages.B, pages.C, pages.D, spectator]) {
            const packet = await projectedPacket(viewer);
            expect(packet.decision ?? null).toBeNull();
            expect(JSON.stringify(packet)).not.toContain("hidden-role-neighbor");
            await expect(viewer.getByTestId("submit-choice")).toHaveCount(0);
          }
          const card = actor.locator("[data-scene-key][data-card-ref=" + permanent + "]");
          const onBoard = await card.click({ trial: true, timeout: 2500 }).then(() => true, error => {
            if (error.name !== "TimeoutError") throw error;
            return false;
          });
          if (onBoard) {
            await card.click();
          } else {
            await form.getByRole("button", { name: "Show choices" }).click();
            await actor.getByRole("button", { name: new RegExp(name) }).click();
          }
          const command = await submitOnce(actor, () => form.getByTestId("submit-choice").press("Enter"), true);
          expect(command.choices).toEqual({ cards: [permanent] });
          previous.push({ affected, category, permanent });
        }
        await spectator.reload();
        await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
        const { players } = (await projectedPacket(spectator)).state;
        expect(players[affected].bf.map((card: { id: string }) => card.id).sort())
          .toEqual(foreign ? [myr, other, last] : [myr, last]);
        if (!foreign) expect(players.A.gy).toContainEqual(expect.objectContaining({ n: "Grizzly Bears" }));
        expect(JSON.stringify(await publicEvents(spectator, gameId))).not.toContain("hidden-role-neighbor");
      });
    });
  }
});
