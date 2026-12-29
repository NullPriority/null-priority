import { expect, test, type Page } from "@playwright/test";
import { projectedPacket } from "./support/playtest.ts";
import { publicEvents, submitOnce, withGame } from "./support/liveInteractions.ts";

async function passAround(players: Page[]) {
  for (const player of players) {
    const pass = player.getByTestId("action-pass");
    await expect(pass).toBeEnabled();
    const command = await submitOnce(player, () => pass.press("Enter"));
    expect(command.action_id).toBe("pass");
  }
}

test.describe("@interaction-live combat assignments", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires the isolated server with native scenes");
  test.setTimeout(260_000);
  test.use({ actionTimeout: 20_000 });

  test("two blockers receive a single split damage batch after both declaration windows", async ({ browser }) => {
    await withGame(browser, "combat", async ({ pages, spectator, gameId }) => {
      const { A, B } = pages;
      const attacker = A.getByTestId("own-battlefield").getByRole("button", { name: /^Inspect Palace Sentinels/ });
      await attacker.press("Space");
      const attack = A.getByRole("button", { name: "Confirm 1 attacker", exact: true });
      await expect(attack).toBeDisabled();
      await A.getByTestId("player-B").getByRole("button", { name: /^Seat B,/ }).press("Enter");
      await expect(attack).toBeEnabled();
      const declaration = await submitOnce(A, () => attack.press("Enter"), true);
      expect(declaration.choices).toEqual({ attackers: { attacker: "B" } });
      await passAround(Object.values(pages));

      const incoming = B.getByTestId("battlefield-A").getByRole("button", { name: /^Inspect Palace Sentinels/ });
      const block = B.getByRole("button", { name: "Confirm blockers", exact: true });
      await expect(block).toBeVisible();
      for (const name of [/^Inspect Grizzly Bears/, /^Inspect Darksteel Myr/]) {
        await B.getByTestId("own-battlefield").getByRole("button", { name }).press("Space");
        await incoming.press("Enter");
      }
      const defense = await submitOnce(B, () => block.press("Enter"), true);
      expect(defense.choices).toEqual({ blocks: { bear: "attacker", myr: "attacker" } });
      await passAround(Object.values(pages));

      await A.reload();
      const panel = A.locator('[data-testid="decision-panel"][data-decision-kind="combat.damage"]');
      await expect(panel).toBeVisible();
      for (const other of [B, spectator]) {
        expect((await projectedPacket(other)).decision ?? null).toBeNull();
        await expect(other.locator(".damage-assignments")).toHaveCount(0);
      }
      const target = (name: string) => panel.getByRole("spinbutton", { name: "Palace Sentinels damage to " + name });
      await target("Grizzly Bears").fill("1");
      await target("Darksteel Myr").fill("1");
      await expect(panel).toContainText("2 assigned · 0 remaining");
      const result = await submitOnce(A, () => panel.getByTestId("submit-choice").press("Enter"), true);
      expect(result.action_id).toBe("assign_damage");
      expect(result.choices.assignments).toHaveLength(2);
      expect(result.choices.assignments).toEqual(expect.arrayContaining([
        { source: "attacker", target: "bear", amount: 1 },
        { source: "attacker", target: "myr", amount: 1 },
      ]));

      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      for (const viewer of [A, B, spectator]) {
        const { players } = (await projectedPacket(viewer)).state;
        expect(players.A.bf).toMatchObject([{ id: "attacker", dmg: 2 }]);
        expect(players.B.bf).toEqual(expect.arrayContaining([
          expect.objectContaining({ id: "bear", dmg: 1 }),
          expect.objectContaining({ id: "myr", dmg: 1 }),
        ]));
        expect(players.B.life).toBe(40);
        const events = await publicEvents(viewer, gameId);
        expect(events.filter(row => row.code === "combat.damage")).toHaveLength(1);
      }
    });
  });
});
