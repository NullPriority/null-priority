import { expect, test } from "@playwright/test";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";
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
