import { expect, test } from "@playwright/test";
import path from "node:path";
import { projectedPacket } from "./support/playtest.ts";
import { passActionAndWait, publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";

test.describe("@interaction-live repeated mode occurrences", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(300_000);
  test.use({ actionTimeout: 16_000 });

  test("cast the second mode twice with independent targets and private draws", async ({ browser }, info) => {
    await withGame(browser, "modes", async ({ pages, spectator, gameId }) => {
      const { A, B, C } = pages;
      const { decision } = await projectedPacket(A);
      const action = decision.legal_actions.find((row: { id: string }) => row.id === "cast:A91");
      const modes = ["mode_2", "mode_2_repeat_2"];
      const cost = "normal+pawprint:" + modes.join(",");
      const offer = action.form.variants.options.find((row: { value: string }) => row.value === cost);
      const schema = offer.fields[0].schema;
      expect(schema.legal_modes).toEqual(modes);
      for (const mode of modes) {
        expect(schema.mode_schemas[mode].groups).toMatchObject([
          { id: mode + "_target_1", min: 1, max: 1, legal_refs: ["B91", "C91"] },
        ]);
      }
      const hands = await Promise.all([B, C].map(async (page, index) =>
        (await projectedPacket(page)).state.players[index ? "C" : "B"].hand.map((card: { id: string }) => card.id)));
      await A.getByTestId("tabletop-hand").getByRole("button", { name: /^Season of the Burrow,/ }).press("Enter");
      await A.getByTestId("choice-cost_option").selectOption(cost);
      const draft = A.getByTestId("public-action-draft");
      const included = draft.getByRole("group", { name: "Modes included in this cost" });
      await expect(included).toContainText("2×");
      await expect(included).toContainText("Exile target nonland permanent");
      await expect(draft.getByRole("checkbox")).toHaveCount(0);
      for (const occurrence of [1, 2]) await expect(draft.getByText("Use " + occurrence + " of Mode 2", { exact: false })).toBeVisible();
      const confirm = A.getByTestId("submit-choice");
      await expect(confirm).toBeDisabled();
      await A.locator('[data-card-ref="B91"]').first().press("Enter");
      await expect(confirm).toBeDisabled();
      await A.locator('[data-card-ref="C91"]').first().press("Enter");
      await expect(confirm).toBeEnabled();
      if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
        await draft.screenshot({ path: path.join(process.env.NP_LAB_CAPTURE, "live-modes.png"), animations: "disabled" });
      }
      const command = await submitOnce(A, () => confirm.press("Enter"), true);
      expect(command.action_id).toBe(action.id);
      expect(command.choices).toEqual({ cost_option: cost, modes,
        targets: { mode_2_target_1: ["B91"], mode_2_repeat_2_target_1: ["C91"] } });
      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      expect((await projectedPacket(spectator)).state.stack).toMatchObject([
        { kind: "spell", n: "Season of the Burrow", modes, targets: ["B91", "C91"] },
      ]);
      for (const pilot of Object.values(pages)) {
        await passActionAndWait(pilot);
      }
      await B.reload();
      await expect(B.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      const observed = await Promise.all([A, B, C, pages.D, spectator].map(page => projectedPacket(page)));
      const history = await publicEvents(spectator, gameId);
      const casts = history.filter(event => event.code === "stack.cast");
      expect(casts).toHaveLength(1);
      const resolution = history.filter(event => event.id > casts[0].id);
      expect(resolution.filter(event => event.code === "permanent.exile")).toHaveLength(2);
      expect(resolution.filter(event => event.code === "card.draw").map(event => event.actor)).toEqual(["B", "C"]);
      for (const [index, seat] of ["B", "C"].entries()) {
        const owner = observed[index + 1].state.players[seat];
        const drawn = owner.hand.filter((card: { id: string }) => !hands[index].includes(card.id));
        expect(drawn).toHaveLength(1);
        for (const [viewer, packet] of observed.entries()) {
          const player = packet.state.players[seat];
          expect(player.ex).toContainEqual(expect.objectContaining({ id: seat + "91" }));
          expect(player.hand_n).toBe(hands[index].length + 1);
          if (viewer !== index + 1) expect(JSON.stringify(packet).includes(drawn[0].id)).toBe(false);
        }
        expect(JSON.stringify(history).includes(drawn[0].id)).toBe(false);
      }
      await expect(spectator.locator('[data-card-ref="B92"]').first()).toBeVisible();
    });
  });

  test("@balor-live Balor requires distinct opponents and gives the artifact choice only to C", async ({ browser }) => {
    await withGame(browser, "balor", async ({ pages, spectator, gameId }) => {
      const { A, B, C, D } = pages;
      // Use the same guest and tab as the page. No route interception or simulated receipt.
      const reject = async (pilot: typeof A, decisionId: string, revision: number, cap: string,
        choices: Record<string, unknown>, code: string) => {
        const receipt = await pilot.evaluate(async input => {
          const modulePath = "/src/api.ts";
          const { api } = await import(modulePath);
          const result = await api.command(input.gameId, {
            protocol_version: "3.0", game_id: input.gameId, command_id: "web-" + crypto.randomUUID(),
            decision_id: input.decisionId, expected_view_revision: input.revision, capability: input.cap,
            action_id: "choose", choices: input.choices,
          });
          return result.receipt;
        }, { gameId, decisionId, revision, cap, choices });
        expect(receipt).toMatchObject({ ok: false, code, state_changed: false, event_ids: [], state_revision: revision });
      };

      const before = (await projectedPacket(B)).state.players;
      const handSize = before.B.hand.length;
      expect(handSize).toBeGreaterThan(0);
      expect(before.D.hand_n).toBeGreaterThan(0);
      expect((await projectedPacket(A)).decision.kind).toBe("combat.attackers");
      const attacker = A.getByTestId("own-battlefield").getByRole("button", { name: /^Inspect Balor/ });
      await attacker.press("Space");
      await A.getByTestId("player-B").getByRole("button", { name: /^Seat B,/ }).press("Enter");
      const attack = A.getByRole("button", { name: "Confirm 1 attacker", exact: true });
      const declaration = await submitOnce(A, () => attack.press("Enter"));
      expect(declaration.choices).toEqual({ attackers: { A91: "B" } });

      const form = A.getByTestId("contextual-decision");
      await expect(form.getByTestId("choice-mode-mode_1")).toBeVisible();
      const offered = await projectedPacket(A);
      const modes = ["mode_1", "mode_2", "mode_3"];
      expect(offered.decision.kind).toBe("semantic.target");
      expect(offered.decision.actor).toBe("A");
      const action = offered.decision.legal_actions.find((row: { id: string }) => row.id === "choose");
      const schema = action.form.fields.find((row: { name: string }) => row.name === "targets").schema;
      expect(schema).toMatchObject({ legal_modes: modes, min_modes: 1, max_modes: 3, globally_distinct: true });
      for (const mode of modes) {
        expect(schema.mode_schemas[mode].groups).toMatchObject([
          { id: mode + "_target_1", min: 1, max: 1, legal_refs: ["B", "C", "D"] },
        ]);
      }
      for (const page of [B, C, D, spectator]) expect((await projectedPacket(page)).decision ?? null).toBeNull();

      // Selecting out of order still emits printed order. Complete every group
      // before testing the duplicate so no missing-field error can mask it.
      for (const mode of [modes[2], modes[0], modes[1]]) await form.getByTestId("choice-mode-" + mode).check();
      const groups = form.locator(".target-control .target-group");
      await expect(groups).toHaveCount(3);
      const select = (index: number, seat: string) => groups.nth(index).getByTestId("choice-target-" + seat).check();
      await select(0, "B");
      await select(1, "B");
      await select(2, "D");
      let writes = 0;
      A.on("request", request => {
        if (request.method() === "POST" && request.url().endsWith("/commands")) writes++;
      });
      const confirm = form.getByTestId("submit-choice");
      await confirm.press("Enter");
      await expect(form.getByRole("alert")).toContainText("requires different targets across groups");
      expect(writes).toBe(0);
      const targets = { mode_1_target_1: ["B"], mode_2_target_1: ["C"], mode_3_target_1: ["D"] };
      await reject(A, offered.decision.id, offered.view_revision, offered.decision.cap,
        { modes, targets: { ...targets, mode_2_target_1: ["B"] } }, "action_rejected");
      const retained = await projectedPacket(A);
      expect(retained.decision.id === offered.decision.id && retained.decision.cap === offered.decision.cap).toBe(true);
      await select(1, "C");
      await expect(form.getByRole("alert")).toHaveCount(0);
      const chosen = await submitOnce(A, () => confirm.press("Enter"));
      expect(chosen.choices).toEqual({ modes, targets });
      expect((await projectedPacket(spectator)).state.stack).toMatchObject([
        { kind: "triggered_ability", ctl: "A", modes, targets: ["B", "C", "D"] },
      ]);
      for (const pilot of [A, B, C, D]) await passActionAndWait(pilot);

      const picker = C.getByTestId("choice-artifact");
      await expect(picker).toBeVisible();
      const paused = await projectedPacket(C);
      expect(paused.decision.kind).toBe("semantic.choice");
      expect(paused.decision.actor).toBe("C");
      expect(paused.decision.ctx.candidates).toEqual(["C91", "C92"]);
      expect(paused.state.players.D.life).toBe(before.D.life);
      const owner = (await projectedPacket(B)).state.players.B;
      expect(owner.hand).toHaveLength(handSize);
      expect(owner.lib_n).toBe(before.B.lib_n - 3);
      expect(owner.gy).toHaveLength(before.B.gy.length + 3);
      const history = await publicEvents(spectator, gameId);
      for (const page of [A, C, D, spectator]) {
        const packet = await projectedPacket(page);
        expect(packet.state.players.B.hand).toBeUndefined();
        expect(packet.state.players.B.hand_n).toBe(handSize);
        for (const card of owner.hand) {
          expect(JSON.stringify(packet).includes(JSON.stringify(card.id))).toBe(false);
          expect(JSON.stringify(history).includes(JSON.stringify(card.id))).toBe(false);
        }
      }
      for (const page of [A, B, D, spectator]) {
        const packet = await projectedPacket(page);
        expect(packet.decision ?? null).toBeNull();
        expect(JSON.stringify(packet).includes(paused.decision.cap)).toBe(false);
        await expect(page.getByTestId("choice-artifact")).toHaveCount(0);
      }
      // A has only its own spent targeting grant. C cannot sacrifice B's artifact.
      await reject(A, paused.decision.id, paused.view_revision, offered.decision.cap,
        { artifact: "C92" }, "unauthorized_capability");
      await reject(C, paused.decision.id, paused.view_revision, paused.decision.cap,
        { artifact: "B91" }, "action_rejected");
      await C.reload();
      await expect(C.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      await expect(picker).toBeVisible();
      expect((await projectedPacket(C)).decision.id).toBe(paused.decision.id);
      await picker.selectOption("C92");
      const payment = await submitOnce(C, () => C.getByTestId("submit-choice").press("Enter"), true);
      expect(payment.choices).toEqual({ artifact: "C92" });
      for (const viewer of [A, B, C, D, spectator]) {
        const { state } = await projectedPacket(viewer);
        expect(state.stack).toEqual([]);
        expect(state.players.B.bf).toContainEqual(expect.objectContaining({ id: "B91" }));
        expect(state.players.C.bf).toContainEqual(expect.objectContaining({ id: "C91" }));
        expect(state.players.C.gy).toMatchObject([{ id: "C92", n: "Ornithopter" }]);
        expect(state.players.D.life).toBe(before.D.life - before.D.hand_n);
      }
    });
  });
});
