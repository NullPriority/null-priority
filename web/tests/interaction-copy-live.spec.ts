import { expect, test } from "@playwright/test";
import path from "node:path";
import { projectedPacket } from "./support/playtest";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions";

test.describe("@interaction-live replicate copies", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(300_000);
  test.use({ actionTimeout: 20_000 });

  test("retarget one copy, retain the other and recover their independent damage", async ({ browser }, info) => {
    await withGame(browser, "copy", async ({ pages, spectator, gameId }) => {
      const { A, B } = pages;
      const { decision } = await projectedPacket(A);
      expect(decision.kind).toBe("semantic.storm");
      const field = decision.legal_actions[0].form.fields[0];
      expect(field).toMatchObject({ control: "copy_targets", copy_count: 2, may_retain_each_default: true });
      const group = field.copies[0].target_schema.groups[0];
      expect(group.legal_refs).toEqual(["A", "B", "C", "D"]);
      for (const other of [B, spectator]) {
        expect((await projectedPacket(other)).decision ?? null).toBeNull();
        await expect(other.getByTestId("choice-copy-0-slot-0")).toHaveCount(0);
      }
      const first = A.getByTestId("choice-copy-0-slot-0");
      const second = A.getByTestId("choice-copy-1-slot-0");
      await expect(first).toHaveValue("__retain_original");
      await first.focus();
      await expect(first).toBeFocused();
      await first.press("ArrowDown");
      await expect(first).toHaveValue("A");
      await first.press("ArrowDown");
      await expect(first).toHaveValue("B");
      await expect(second).toHaveValue("__retain_original");
      if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
        await A.getByTestId("adaptive-decision").locator("dialog").screenshot({
          path: path.join(process.env.NP_LAB_CAPTURE, "live-copy.png"), animations: "disabled",
        });
      }
      const command = await submitOnce(A, () => A.getByTestId("submit-choice").press("Enter"), true);
      expect(command.choices).toEqual({ copy_targets: [[{ group: group.id, ref: "B" }], [{ retain: 0 }]] });
      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      expect((await projectedPacket(spectator)).state.stack).toMatchObject([
        { kind: "spell_copy", targets: ["D"] }, { kind: "spell_copy", targets: ["B"] },
        { kind: "spell", targets: ["D"] },
      ]);
      for (let resolution = 0; resolution < 3; resolution++) {
        for (const pilot of Object.values(pages)) {
          const pass = pilot.getByTestId("action-pass");
          await expect(pass).toBeEnabled();
          await submitOnce(pilot, () => pass.press("Enter"));
          await expect(pass).toBeHidden();
        }
      }
      await A.reload();
      await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      for (const viewer of [A, spectator]) {
        const { state } = await projectedPacket(viewer);
        expect(state.stack ?? []).toHaveLength(0);
        expect(state.players.B.life).toBe(39);
        expect(state.players.D.life).toBe(38);
        await expect(viewer.getByTestId("player-B").getByLabel("39 life", { exact: true })).toBeVisible();
        await expect(viewer.getByTestId("player-D").getByLabel("38 life", { exact: true })).toBeVisible();
        const events = await publicEvents(viewer, gameId);
        expect(events.filter(event => event.code === "stack.replicate.copy")).toHaveLength(1);
        expect(events.filter(event => event.code === "effect.damage")).toHaveLength(3);
      }
    });
  });
});
