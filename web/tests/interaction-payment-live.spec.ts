import { expect, test, type Page } from "@playwright/test";
import path from "node:path";
import { passRoundAndReloadA, publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

test.describe("@interaction-live split mana", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.use({ actionTimeout: 12_000 });
  test.setTimeout(240_000);

  test("storage counters fund an announced split with an explicit snow lot", async ({ browser }, info) => {
    await withGame(browser, "payment", async ({ pages: { A, B }, spectator, gameId }) => {
      const { decision } = await projectedPacket(A);
      const action = decision.legal_actions.find((row: { id: string }) => row.id === "activate:fungal-reaches:ab3");
      const lots = action.form.fields.find((field: { name: string }) => field.name === "mana_pool_payment").rows;
      const snow = lots.find((lot: { label: string }) => lot.label.includes("Snow"));
      expect(lots).toHaveLength(2);
      expect(snow.maximum).toBe(1);
      for (const other of [B, spectator]) {
        expect(JSON.stringify(await projectedPacket(other)).includes(snow.id)).toBe(false);
      }
      const land = A.getByTestId("own-battlefield").getByRole("button", { name: /^Inspect Fungal Reaches/ });
      await land.press("Enter");
      const use = A.locator(".inline-activation").filter({ hasText: "Remove X storage counters" }).first();
      await use.press("Enter");
      const x = A.getByTestId("choice-x");
      await x.fill("3");
      await A.getByRole("spinbutton", { name: "R mana to add" }).fill("1");
      await A.getByRole("spinbutton", { name: "G mana to add" }).fill("2");
      await A.locator(".mana-pool summary").press("Enter");
      await A.getByRole("spinbutton", { name: snow.label, exact: true }).press("ArrowUp");
      if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium") {
        await A.locator("form").filter({ has: x }).screenshot({
          path: path.join(process.env.NP_LAB_CAPTURE, "live-payment.png"), animations: "disabled",
        });
      }
      const command = await submitOnce(A, () => A.getByTestId("submit-choice").press("Enter"), true);
      expect(command.action_id).toBe(action.id);
      expect(command.choices).toMatchObject({ x: 3, mana_output: { R: 1, G: 2 }, mana_pool_payment: { [snow.id]: 1 } });
      await A.reload();
      await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      const after = await projectedPacket(A);
      expect(after.state.players.A.mana).toMatchObject({ R: 1, G: 2, C: 1 });
      expect(after.decision.ctx.mana_pool_rows).toBeUndefined();
      const observed = await projectedPacket(spectator);
      const result = observed.state.players.A.bf.find((card: { id: string }) => card.id === action.source);
      expect(result.ctr).toEqual({ charge: 1 });
      expect((await publicEvents(spectator, gameId)).filter(row => row.code === "mana.ability")).toHaveLength(1);
    });
  });
});


test.describe("@interaction-live printed artifact choices", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated native scene server");
  test.use({ actionTimeout: 15_000 });
  test.setTimeout(220_000);

  async function reject(pilot: Page, gameId: string, packet: Awaited<ReturnType<typeof projectedPacket>>,
    action: string, choices: Record<string, unknown>, code: string) {
    const result = await pilot.evaluate(async input => {
      const modulePath = "/src/api.ts";
      const { api } = await import(modulePath);
      const { receipt } = await api.command(input.gameId, {
        protocol_version: "3.0", game_id: input.gameId, command_id: "web-" + crypto.randomUUID(),
        decision_id: input.id, expected_view_revision: input.revision, capability: input.cap,
        action_id: input.action, choices: input.choices,
      });
      return receipt;
    }, { gameId, id: packet.decision.id, revision: packet.view_revision, cap: packet.decision.cap, action, choices });
    expect(result).toMatchObject({ ok: false, code, state_changed: false, event_ids: [] });
  }

  test("Necron Overlord reserves the only mana source before offering a tap", async ({ browser }) => {
    await withGame(browser, "artifact-tap", async ({ pages, spectator, gameId }) => {
      const { A, B } = pages;
      const before = await projectedPacket(A);
      const action = before.decision.legal_actions.find((a: { id: string }) => a.id.startsWith("activate:A91:"));
      const field = (name: string) => action.form.fields.find((f: { name: string }) => f.name === name);
      expect(field("x")).toMatchObject({ control: "integer", minimum: 0, maximum: 1 });
      expect(field("cost_objects")).toMatchObject({
        control: "refs", count_from: "x", distinct: true, minimum: 0, maximum: 1,
        options: [{ value: "A93" }],
      });
      const [group] = field("targets").schema.groups;
      expect([...group.legal_refs].sort()).toEqual(["B", "C", "D"]);
      const targets = { [group.id]: ["B"] };
      for (const viewer of [B, spectator]) {
        const projected = JSON.stringify(await projectedPacket(viewer));
        expect(projected.includes(before.decision.cap)).toBe(false);
        expect(projected).not.toContain("C96");
      }
      await reject(A, gameId, before, action.id, { targets, x: 1, cost_objects: ["A92"] }, "action_rejected");
      const retained = await projectedPacket(A);
      expect(retained.view_revision).toBe(before.view_revision);
      expect(retained.decision.id).toBe(before.decision.id);
      await A.getByTestId("own-battlefield").getByRole("button", { name: /^Inspect Necron Overlord/ }).press("Enter");
      await A.locator(".inline-activation").filter({ hasText: /Tap X untapped artifacts|target opponent loses X life/i }).first().press("Enter");
      await A.getByTestId("choice-x").fill("1");
      await expect(A.getByTestId("choice-cost_objects-A92")).toHaveCount(0);
      await A.getByTestId("choice-cost_objects-A93").check();
      await A.getByRole("button", { name: "Choose from list", exact: true }).press("Enter");
      await A.getByTestId("choice-target-B").check();
      await A.getByRole("button", { name: "Review", exact: true }).press("Enter");
      const sent = await submitOnce(A, () => A.getByTestId("submit-choice").press("Enter"), true);
      expect(sent.action_id).toBe(action.id);
      expect(sent.choices).toMatchObject({ x: 1, cost_objects: ["A93"], targets });
      const pending = (await projectedPacket(spectator)).state;
      expect(pending.stack).toMatchObject([{ targets: ["B"] }]);
      for (const id of ["A91", "A92", "A93"]) {
        expect(pending.players.A.bf).toContainEqual(expect.objectContaining({ id, tap: 1 }));
      }
      await passRoundAndReloadA(pages, gameId);
      const after = (await projectedPacket(A)).state;
      expect(after.players.B.life).toBe(before.state.players.B.life - 1);
      expect(after.stack).toHaveLength(0);
      expect(JSON.stringify(await publicEvents(spectator, gameId))).not.toContain("C96");
    });
  });

  test("Technomancer enforces the combined return budget across a reload", async ({ browser }) => {
    await withGame(browser, "artifact-return", async ({ pages: { A, B, D }, spectator, gameId }) => {
      const offer = await projectedPacket(A);
      expect(offer.decision.kind).toBe("semantic.choice");
      const action = offer.decision.legal_actions.find((a: { id: string }) => a.id === "choose");
      const [three, two, other] = ["SALVAGE_A_TOP_0", "SALVAGE_A_TOP_1", "SALVAGE_A_TOP_2"];
      expect(action.form.fields).toMatchObject([{
        name: "cards", control: "refs", distinct: true, minimum: 0, maximum: 5,
        mana_value_budget: { maximum: 6, values: { [three]: 3, [two]: 2, [other]: 2, A94: 1, A95: 0 } },
      }]);
      const pick = (ref: string) => A.getByTestId("choice-cards-" + ref);
      for (const viewer of [B, D, spectator]) {
        const packet = await projectedPacket(viewer);
        expect(packet.decision ?? null).toBeNull();
        expect(JSON.stringify(packet).includes(offer.decision.cap)).toBe(false);
        expect(JSON.stringify(packet)).not.toContain("C96");
        await expect(viewer.getByTestId("choice-cards-" + three)).toHaveCount(0);
      }
      const seven = { cards: [three, two, other] };
      let writes = 0;
      A.on("request", request => {
        if (request.method() === "POST" && request.url().endsWith("/commands")) writes++;
      });
      for (const ref of seven.cards) await pick(ref).check();
      await A.getByTestId("submit-choice").press("Enter");
      await expect(A.getByRole("alert").filter({ hasText: "total mana value 7" })).toBeVisible();
      expect(writes).toBe(0);
      await reject(A, gameId, offer, "choose", seven, "action_rejected");
      await reject(A, gameId, offer, "choose", { cards: ["stale-reference"] }, "action_rejected");
      await reject(A, gameId, offer, "choose", { cards: ["B95"] }, "action_rejected");
      await A.reload();
      await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      await expect(A.getByTestId("meridian-field")).toBeVisible();
      const retained = await projectedPacket(A);
      expect(retained.view_revision).toBe(offer.view_revision);
      expect(retained.decision.id).toBe(offer.decision.id);
      const cards = [three, two, "A94", "A95"];
      for (const ref of cards) await pick(ref).check();
      await pick(other).uncheck();
      const command = await submitOnce(A, () => A.getByTestId("submit-choice").press("Enter"), true);
      expect(command.choices).toEqual({ cards });
      await reject(A, gameId, retained, "choose", { cards }, "stale_decision");
      const after = (await projectedPacket(spectator)).state.players;
      for (const id of cards) expect(after.A.bf).toContainEqual(expect.objectContaining({ id }));
      expect(after.A.gy).toContainEqual(expect.objectContaining({ id: other }));
      expect(after.B.gy).toContainEqual(expect.objectContaining({ id: "B95" }));
      const history = await publicEvents(spectator, gameId);
      expect(JSON.stringify(history)).not.toContain("C96");
      expect(history.filter(event => event.code === "card.mill")).toHaveLength(1);
    });
  });
});
