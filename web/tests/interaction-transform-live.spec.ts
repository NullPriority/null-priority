import { expect, test } from "@playwright/test";
import { submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

test.describe("@interaction-live transform opponent designation", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(270_000);
  test.use({ actionTimeout: 20_000 });

  test("Moonmist waits for both controllers before transforming their Envoys", async ({ browser }) => {
    await withGame(browser, "transform", async ({ pages, spectator, gameId }) => {
      const viewers = [...Object.values(pages), spectator];
      for (const [seat, choice] of [["A", "C"], ["B", "D"]] as const) {
        const actor = pages[seat];
        if (seat === "B") {
          await actor.reload();
          await expect(actor.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
        }
        const { decision } = await projectedPacket(actor);
        expect(decision).toMatchObject({
          actor: seat, kind: "permanent.transform_opponent",
          ctx: {
            card: seat + "91",
            previous_opponents: seat === "A" ? [] : [{ card: "A91", opponent: "C" }],
          },
        });
        const [field] = decision.legal_actions[0].form.fields;
        expect(field.name).toBe("choice");
        expect(field.options.map((option: { value: string }) => option.value).sort())
          .toEqual(["A", "B", "C", "D"].filter(id => id !== seat));
        for (const viewer of viewers) {
          const packet = await projectedPacket(viewer);
          if (viewer !== actor) {
            expect(packet.decision ?? null).toBeNull();
            expect(JSON.stringify(packet)).not.toContain(decision.cap);
          }
          for (const controller of ["A", "B"]) {
            expect(packet.state.players[controller].bf).toMatchObject([
              { id: controller + "91", n: "Trial Envoy" },
            ]);
          }
        }
        await actor.getByTestId("meridian-field").locator('[data-seat-target="' + choice + '"]').click();
        const command = await submitOnce(actor, () => actor.getByTestId("submit-choice").press("Enter"), true);
        expect(command.action_id).toBe("choose");
        expect(command.choices).toEqual({ choice });
      }

      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      for (const viewer of viewers) {
        const { state } = await projectedPacket(viewer);
        for (const controller of ["A", "B"]) {
          expect(state.players[controller].bf).toMatchObject([
            { id: controller + "91", n: "Trial Rival" },
          ]);
        }
      }
    });
  });
});
