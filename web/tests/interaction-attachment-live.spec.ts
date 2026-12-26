import { expect, test } from "@playwright/test";
import { passActionAndWait, publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

test("@interaction-live Gift of Immortality reattaches to one of the two returned creatures", async ({ browser }) => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(240_000);
  await withGame(browser, "attachment", async ({ pages: { A, B, C, D }, spectator, gameId }) => {
    const { decision } = await projectedPacket(A);
    expect(decision.kind).toBe("aura.entry");
    expect(decision.ctx.target_schema.legal_refs).toEqual(["gift-original-creature", "gift-recluse"]);
    const hidden = "gift-private-fourth-seat-card";
    expect(JSON.stringify(await projectedPacket(D))).toContain(hidden);
    for (const page of [A, B, C, spectator]) {
      expect(JSON.stringify(await projectedPacket(page))).not.toContain(hidden);
    }
    for (const page of [B, C, D, spectator]) {
      await expect(page.getByTestId("choice-aura_target")).toHaveCount(0);
      expect((await projectedPacket(page)).decision?.kind).not.toBe("aura.entry");
    }
    const select = A.getByTestId("choice-aura_target");
    await expect(select.getByRole("option")).toHaveText(["Grizzly Bears · Seat A", "Glowstone Recluse · Seat A"]);
    const resolutions = async () => (await publicEvents(spectator, gameId)).filter(row => row.code === "stack.resolve").length;
    const before = await resolutions();
    await select.selectOption({ label: "Glowstone Recluse · Seat A" });
    const command = await submitOnce(A, () => A.getByTestId("submit-choice").click(), true);
    expect(command.choices).toEqual({ aura_target: "gift-recluse" });
    await expect(select).toHaveCount(0);
    await spectator.reload();
    await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
    const after = await projectedPacket(spectator);
    expect(after.state.players.A.bf).toContainEqual(expect.objectContaining({
      n: "Gift of Immortality", at: "gift-recluse",
    }));
    expect(JSON.stringify(after)).not.toContain(hidden);
    expect(await resolutions()).toBe(before + 1);
  });
});

test("@interaction-live @stonehewer-live Stonehewer Giant privately finds Equipment and attaches without targeting", async ({ browser }) => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(240_000);
  await withGame(browser, "stonehewer", async ({ pages, spectator, gameId }) => {
    const { A, B, C, D } = pages;
    const others = [B, C, D, spectator];
    const history = () => publicEvents(spectator, gameId);
    const shuffles = async () => (await history()).filter(row => row.code === "library.shuffle").length;
    const start = await shuffles();
    const before = await projectedPacket(A);
    const activate = before.decision.legal_actions.find((row: { id: string }) => row.id.startsWith("activate:A91:"));
    expect(activate).toBeTruthy();
    await A.getByTestId("own-battlefield").getByRole("button", { name: /^Inspect Stonehewer Giant/ }).press("Enter");
    await A.locator('.inline-activation[aria-disabled="false"]').filter({ hasText: /search your library/i }).first().press("Enter");
    const confirm = A.getByTestId("submit-choice");
    const paid = await submitOnce(A, () => confirm.press("Enter"));
    expect(paid.action_id).toBe(activate.id);
    expect(paid.choices ?? {}).not.toHaveProperty("targets");
    const stacked = (await projectedPacket(spectator)).state;
    expect(stacked.players.A.bf).toContainEqual(expect.objectContaining({ id: "A91", tap: 1 }));
    expect(stacked.stack).toMatchObject([{ kind: "activated_ability", ctl: "A" }]);
    for (const pilot of [A, B, C, D]) await passActionAndWait(pilot);

    const find = A.getByTestId("choice-card");
    await expect(find).toBeVisible();
    const search = await projectedPacket(A);
    expect(search.decision).toMatchObject({
      kind: "semantic.choice", actor: "A", ctx: { operation: "search_equipment_and_attach", search_cards: [{ id: "A94" }] },
    });
    const action = search.decision.legal_actions.find((row: { id: string }) => row.id === "choose");
    expect(action.choice_schema.rules_may_fail_to_find).toBe(true);
    expect(action.form.fields).toMatchObject([{ name: "card", control: "ref", required: false, options: [{ value: "A94" }] }]);
    await expect(find.locator('option[value=""]')).toHaveCount(1);
    for (const viewer of others) {
      const packet = await projectedPacket(viewer);
      expect(packet.decision ?? null).toBeNull();
      expect(JSON.stringify(packet)).not.toMatch(/"A94"|"A95"|Stormrider Rig/);
      expect(JSON.stringify(packet).includes(search.decision.cap)).toBe(false);
      await expect(viewer.getByTestId("choice-card")).toHaveCount(0);
    }
    expect(JSON.stringify(await history())).not.toMatch(/"A94"|"A95"|Stormrider Rig/);
    await find.selectOption("A94");
    const found = await submitOnce(A, () => confirm.press("Enter"), true);
    expect(found.choices).toEqual({ card: "A94" });

    const lookout = A.getByTestId("choice-objects-A92");
    await expect(lookout).toBeVisible();
    const attach = await projectedPacket(A);
    expect(attach.decision.id).not.toBe(search.decision.id);
    expect(attach.decision.ctx.operation).toBe("search_equipment_and_attach");
    expect(attach.decision.ctx.search_cards).toBeUndefined();
    const choice = attach.decision.legal_actions.find((row: { id: string }) => row.id === "choose");
    expect(choice.form.fields).toMatchObject([{ name: "objects", control: "refs", minimum: 1, maximum: 1, required: true }]);
    expect([...choice.choice_schema.legal_refs].sort()).toEqual(["A91", "A92"]);
    expect(attach.state.players.A.bf).toContainEqual(expect.objectContaining({ id: "A94", n: "Stormrider Rig" }));
    expect(await shuffles()).toBe(start);
    for (const viewer of others) {
      const packet = await projectedPacket(viewer);
      expect(packet.decision ?? null).toBeNull();
      expect(JSON.stringify(packet).includes(attach.decision.cap)).toBe(false);
      expect(JSON.stringify(packet)).not.toContain('"A95"');
      await expect(viewer.getByTestId("choice-objects-A92")).toHaveCount(0);
    }

    // The stale search grant and a protected recipient must both leave the new choice usable.
    for (const [stale, expected] of [[true, "stale_decision"], [false, "action_rejected"]] as const) {
      const packet = stale ? search : attach;
      const receipt = await A.evaluate(async input => {
        const modulePath = "/src/api.ts";
        const { api } = await import(modulePath);
        const result = await api.command(input.gameId, {
          protocol_version: "3.0", game_id: input.gameId, command_id: "web-" + crypto.randomUUID(),
          decision_id: input.id, expected_view_revision: input.revision, capability: input.cap,
          action_id: "choose", choices: input.choices,
        });
        return result.receipt;
      }, { gameId, id: packet.decision.id, revision: packet.view_revision, cap: packet.decision.cap,
        choices: stale ? { card: "A94" } : { objects: ["A93"] } });
      expect(receipt).toMatchObject({ ok: false, code: expected, state_changed: false,
        state_revision: attach.view_revision, event_ids: [] });
    }
    await A.reload();
    await expect(A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
    await expect(lookout).toBeVisible();
    const retained = await projectedPacket(A);
    expect(retained.decision.id).toBe(attach.decision.id);
    expect(retained.view_revision).toBe(attach.view_revision);
    await lookout.check();
    const equipped = await submitOnce(A, () => confirm.press("Enter"), true);
    expect(equipped.choices).toEqual({ objects: ["A92"] });
    await spectator.reload();
    await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
    const visible = await projectedPacket(spectator);
    expect(visible.state.players.A.bf).toContainEqual(expect.objectContaining({
      id: "A94", n: "Stormrider Rig", at: "A92",
    }));
    expect(visible.state.stack).toHaveLength(0);
    expect(await shuffles()).toBe(start + 1);
    expect(JSON.stringify([visible, await history()])).not.toContain('"A95"');
  });
});
