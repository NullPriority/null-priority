import { expect, test } from "@playwright/test";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

test("@interaction-live entry replacement chooses a nonland name and restricts only the matching cast", async ({ browser }) => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(240_000);
  await withGame(browser, "entry-name", async ({ pages: { A, B }, spectator, gameId }) => {
    const { decision } = await projectedPacket(A);
    expect(decision.kind).toBe("replacement.order");
    const [replacement] = Object.keys(decision.ctx.card_name_choices);
    expect(decision.ctx.card_name_choices[replacement].nonland).toBe(true);
    await expect(spectator.getByTestId("choice-card_name")).toHaveCount(0);
    await A.getByTestId("choice-replacement").selectOption(replacement);
    const input = A.getByRole("combobox", { name: "Card name" });
    const confirm = A.getByTestId("submit-choice");
    await input.fill("Island");
    const [denied] = await Promise.all([
      A.waitForResponse(response => response.url().endsWith("/commands")),
      confirm.press("Enter"),
    ]);
    const rejection = (await denied.json()).receipt;
    expect(rejection.ok).toBe(false);
    expect(rejection.summary).toMatch(/nonland/i);
    expect((await projectedPacket(A)).decision.id).toBe(decision.id);
    expect((await publicEvents(spectator, gameId)).some(row => row.code === "card.name.chosen")).toBe(false);

    const [suggestions] = await Promise.all([
      A.waitForResponse(response => response.url().endsWith("/me/card-names")
        && response.request().postDataJSON().query === "shock", { timeout: 15_000 }),
      input.fill("shock"),
    ]);
    expect(suggestions.request().postDataJSON()).toEqual({ query: "shock", scope: "nonland" });
    await expect(A.getByRole("option", { name: "Shock", exact: true })).toBeVisible();
    await expect(input).toBeFocused();
    await A.keyboard.press("ArrowDown");
    await expect(A.getByRole("option", { name: "Shock", exact: true })).toHaveAttribute("aria-selected", "true");
    await A.keyboard.press("Enter");
    await expect(input).toHaveValue("Shock");
    const accepted = await submitOnce(A, () => confirm.press("Enter"), true);
    expect(accepted.choices).toEqual({ replacement, card_name: "Shock" });
    expect(accepted.command_id).not.toBe(rejection.command_id);

    await spectator.reload();
    await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
    expect((await projectedPacket(spectator)).state.players.A.bf).toContainEqual(
      expect.objectContaining({ n: "Meddling Mage", chosen_name: "Shock" }),
    );
    const names = (await publicEvents(spectator, gameId)).filter(row => row.code === "card.name.chosen");
    expect(names).toHaveLength(1);
    expect(names[0].summary).toContain("Shock");
    await expect(A.getByTestId("action-pass")).toBeEnabled();
    await submitOnce(A, () => A.getByTestId("action-pass").click());
    const actions = (await projectedPacket(B)).decision.legal_actions;
    const cast = actions.filter((action: { action: string }) => action.action === "cast");
    expect(cast.some((action: { card: string }) => action.card === "private-shot")).toBe(false);
    expect(cast.some((action: { card: string }) => action.card === "private-bolt")).toBe(true);
    const observer = JSON.stringify(await projectedPacket(spectator));
    expect(/private-shot|private-bolt/.test(observer)).toBe(false);
  });
});

test("@interaction-live Siege faction survives reconnect in public inspection", async ({ browser }) => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(240_000);
  await withGame(browser, "siege", async ({ pages: { A, B }, spectator, gameId }) => {
    const { decision } = await projectedPacket(A);
    expect(decision.kind).toBe("replacement.order");
    const choice = decision.ctx.options.find((row: { id: string }) => row.id.endsWith(":Dragons"));
    expect(choice).toBeDefined();
    for (const viewer of [B, spectator]) await expect(viewer.getByTestId("choice-replacement")).toHaveCount(0);
    await A.getByTestId("choice-replacement").selectOption(choice.id);
    const answer = await submitOnce(A, () => A.getByTestId("submit-choice").press("Enter"), true);
    expect(answer.choices).toEqual({ replacement: choice.id });
    await spectator.reload();
    await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
    for (const viewer of [A, B, spectator]) {
      await expect.poll(async () => (await projectedPacket(viewer)).state.players.A.bf
        .find((row: { n: string }) => row.n === "Citadel Siege")?.chosen_faction).toBe("Dragons");
    }
    await spectator.getByRole("button", { name: /Citadel Siege/ }).first().focus();
    await expect(spectator.getByRole("list", { name: "Current designations" })
      .getByText("Chosen faction · Dragons", { exact: true })).toBeVisible();
  });
});
