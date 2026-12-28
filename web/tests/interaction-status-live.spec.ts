import { expect, test, type Page } from "@playwright/test";
import path from "node:path";
import { projectedPacket } from "./support/playtest.ts";
import { submitOnce, withGame } from "./support/liveInteractions.ts";

async function status(page: Page) {
  const button = page.getByRole("button", { name: "Table status", exact: true });
  await expect(button).toBeVisible();
  await button.press("Enter");
  const panel = page.getByRole("dialog", { name: "Table status" });
  await expect(panel).toBeVisible();
  await expect(panel).toBeFocused();
  return panel;
}

async function pass(page: Page) {
  const action = page.getByTestId("action-pass");
  await expect(action).toBeEnabled();
  const command = await submitOnce(page, () => action.click(), true);
  expect(command.choices).toEqual({});
}

test.describe("@interaction-live persistent table status", () => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(200_000);
  test.use({ actionTimeout: 15_000 });

  for (const scene of ["monarch", "initiative"] as const) {
    test(scene + " appears only after the resolving pass and survives reload", async ({ browser }) => {
      await withGame(browser, scene, async ({ pages, spectator, gameId }) => {
        await expect(spectator.getByTestId("table-facts")).toHaveCount(0);
        if (scene === "monarch") {
          const passed = (await projectedPacket(spectator)).state.turn.passes;
          expect(passed).toEqual(["A", "B", "C"]);
          await spectator.getByTestId("open-game-menu").click();
          await spectator.getByTestId("inspect-game").click();
          await expect(spectator.getByTestId("game-inspection")).toContainText("A → B → C");
        }
        await pass(pages.D);
        const title = scene === "monarch" ? "Monarch" : "Initiative";
        await expect.poll(async () => (await projectedPacket(spectator)).state.game[scene]).toBe("A");
        if (scene === "initiative") {
          for (const page of Object.values(pages)) await pass(page);
        }
        await spectator.reload();
        await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
        for (const page of [pages.B, spectator]) {
          const panel = await status(page);
          await expect(panel).toContainText("Seat A");
          await expect(panel).toContainText(title);
          if (scene === "initiative") {
            await expect(panel).toContainText("Undercity · Secret Entrance");
            await expect(panel).toContainText("Forge / Lost Well");
          }
          await page.keyboard.press("Escape");
          await expect(panel).toBeHidden();
          await expect(page.getByTestId("table-facts")).toBeFocused();
        }
      });
    });
  }

  test("issued dungeon route updates the map without making the map an action", async ({ browser }, info) => {
    await withGame(browser, "dungeon", async ({ pages: { A, B }, spectator, gameId }) => {
      for (const page of [A, B, spectator]) {
        const map = page.getByTestId("player-A").locator('[data-dungeon-seat="A"]');
        await expect(map).toBeVisible();
        await expect(map).toHaveAttribute("data-current-room", "Secret Entrance");
        await expect(page.locator("[data-dungeon-seat]")).toHaveCount(1);
      }
      const map = spectator.locator('[data-dungeon-seat="A"]');
      await map.click();
      const inspect = spectator.getByRole("dialog", { name: /Seat A.*Undercity.*Secret Entrance/ });
      await expect(inspect).toBeVisible();
      await expect(inspect.getByRole("button")).toHaveCount(1);
      await expect(inspect).toContainText("Paths to Forge · Lost Well");
      await spectator.keyboard.press("Escape");
      await expect(inspect).toBeHidden();
      const panel = await status(spectator);
      await expect(panel).toContainText("Secret Entrance");
      await expect(panel.getByRole("button")).toHaveCount(1);
      await A.getByTestId("choice-choice").selectOption("undercity:2");
      const answer = await submitOnce(A, () => A.getByTestId("submit-choice").press("Enter"), true);
      expect(answer.choices).toEqual({ choice: "undercity:2" });
      await expect(panel).toContainText("Undercity · Lost Well");
      await expect(map).toHaveAttribute("data-current-room", "Lost Well");
      await expect(B.locator('[data-dungeon-seat="A"]')).toHaveAttribute("data-current-room", "Lost Well");
      await expect(panel).not.toContainText("Secret Entrance");
      await spectator.reload();
      await expect(spectator.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
      await expect(map).toHaveAttribute("data-current-room", "Lost Well");
      const again = await status(spectator);
      await expect(again).toContainText("Lost Well");
      if (process.env.NP_LAB_CAPTURE && info.project.name === "chromium")
        await again.screenshot({ path: path.join(process.env.NP_LAB_CAPTURE, "live-undercity.png") });
    });
  });
});

test("@interaction-lab public statuses fit on a phone without exposing concealed identities", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 420 });
  await page.goto("/tabletop-showcase?showcase=1&lab=1");
  await page.evaluate(async () => {
    const surface = "/tests/support/session-outcomes.tsx";
    (await import(surface)).mountFacts();
  });
  const button = page.getByTestId("table-facts");
  await button.press("Enter");
  const panel = page.getByRole("dialog", { name: "Table status" });
  for (const text of ["Night", "City’s blessing", "Enduring story", "Dungeons completed · 2",
    "Exile pile 1 · 1 face up · 3 face down", "Companion · Public creature", "Sticker sheets · Sample",
    "Seat A · Sample spell · Assist from Seat B"]) await expect(panel).toContainText(text);
  await expect(panel).toContainText("Attacking band 1 · Guard (Seat A), Face-down card (Seat A), Unavailable attacker");
  await panel.getByText("Left the game · 1 known").press("Enter");
  await expect(panel).toContainText("Former commander");
  await expect(panel).not.toContainText("Hidden object");
  expect(await panel.evaluate(el => el.scrollWidth <= el.clientWidth && el.getBoundingClientRect().bottom <= innerHeight)).toBe(true);
  await page.keyboard.press("Escape");
  await expect(panel).toBeHidden();
  await expect(button).toBeFocused();
  await button.press("Enter");
  await panel.getByRole("button", { name: "Close table status" }).press("Enter");
  await expect(panel).toBeHidden();
  await expect(button).toBeFocused();
});
