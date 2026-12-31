import { expect, test } from "@playwright/test";
import { submitOnce, withGame } from "./support/liveInteractions.ts";
import { projectedPacket } from "./support/playtest.ts";

test("@interaction-live creature type search grants Rally the Ranks only to matching creatures you control", async ({ browser }) => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(240_000);
  await withGame(browser, "vocabulary", async ({ pages: { A, B, C, D }, spectator, gameId }) => {
    const { decision } = await projectedPacket(A);
    expect(decision.kind).toBe("replacement.order");
    const types = decision.ctx.entry_creature_types;
    const replacement = Object.keys(types).find(key => types[key].label === "Elf");
    expect(replacement).toBeTruthy();
    const search = { name: "Search all creature types" };
    for (const observer of [B, C, D, spectator]) {
      await expect(observer.getByRole("searchbox", search)).toHaveCount(0);
      const packet = await projectedPacket(observer);
      expect(packet.decision).toBeNull();
      expect(JSON.stringify(packet)).not.toContain("entry_creature_types");
    }

    const choice = A.getByTestId("contextual-decision");
    const input = choice.getByRole("searchbox", search);
    const elf = choice.getByRole("radio", { name: "Elf", exact: true });
    const brush = choice.getByRole("radio", { name: "Brushwagg", exact: true });
    await expect(elf).toBeVisible();
    await expect(brush).toHaveCount(0);
    await input.fill("brush");
    await expect(brush).toBeVisible();
    await input.press("Enter");
    expect((await projectedPacket(A)).decision.id).toBe(decision.id);
    await input.fill("elf");
    await elf.press("Space");
    await expect(elf).toBeChecked();
    const command = await submitOnce(A, () => choice.getByTestId("submit-choice").press("Enter"), true);
    expect(command.choices).toEqual({ replacement });

    for (const page of [A, spectator]) {
      await page.reload();
      await expect(page.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      await expect(page.getByRole("searchbox", search)).toHaveCount(0);
      const { state } = await projectedPacket(page);
      expect(state.players.A.bf).toEqual(expect.arrayContaining([
        expect.objectContaining({ n: "Rally the Ranks" }),
        expect.objectContaining({ n: "Llanowar Elves", p: 2, q: 2 }),
        expect.objectContaining({ n: "Baleful Strix", p: 1, q: 1 }),
      ]));
      expect(state.players.B.bf).toContainEqual(expect.objectContaining({ n: "Llanowar Elves", p: 1, q: 1 }));
      expect(JSON.stringify(state)).not.toContain("Shared Triumph");
    }
  });
});
