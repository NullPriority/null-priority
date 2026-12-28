import { expect, test, type Page } from "@playwright/test";
import { account } from "./support/accountJourney";
import { withGame } from "./support/liveInteractions";

async function openSettings(page: Page) {
  const guest = { guest_id: "1".repeat(32), display_name: "Red October", discord_linked: true, expires_at: "2099-01-01" };
  const replies: Record<string, unknown> = {
    system: { card_data: { ready: true } },
    me: { guest },
    "auth/providers": { discord: true },
    "me/decks": { decks: [] },
    "me/games": { games: [] },
    "me/table-preferences": { guest_id: guest.guest_id, preferences: {}, colors: null },
    "me/discord-social": {
      available: false, private_notices: true, notifications_enabled: true, offline_invites: true, friend_requests: false,
    },
    "me/discord-invites": { available: true, enabled: true },
  };
  await page.route("**/api/v1/**", route => {
    const json = replies[new URL(route.request().url()).pathname.slice("/api/v1/".length)];
    return route.fulfill(json ? { json } : { status: 404, json: { detail: "Unavailable." } });
  });
  await page.goto("/tabletop");
  await account(page);
  const panel = page.getByTestId("account-dialog");
  await expect(panel.getByRole("checkbox")).toHaveCount(4);
  await page.evaluate(() => document.fonts.ready);
  return panel;
}

test("account switches stay beside their labels and audio stays reachable across viewports", async ({ page }, info) => {
  const panel = await openSettings(page);
  for (const [width, height] of [[1366, 768], [390, 844], [844, 390], [320, 568]]) {
    await page.setViewportSize({ width, height });
    await expect(panel).toBeInViewport({ ratio: .99 });
    await expect(panel.getByRole("heading", { name: "Account settings" })).toBeFocused();
    await expect(panel.getByRole("button", { name: "Close account settings" })).toBeInViewport();
    await expect.poll(() => panel.evaluate(node => node.scrollWidth - node.clientWidth)).toBe(0);
    for (const input of await panel.getByRole("checkbox").all()) {
      const row = input.locator("..");
      const box = await input.boundingBox();
      const parent = await row.boundingBox();
      expect(box!.width).toBeLessThan(parent!.width / 4);
      expect(box!.x).toBeGreaterThan(parent!.x + parent!.width / 2);
      expect(Math.abs(box!.y + box!.height / 2 - parent!.y - parent!.height / 2)).toBeLessThan(2);
    }
    await page.screenshot({ path: info.outputPath(`settings-${width}.png`) });
    if (width < 800 || height < 500) {
      await page.mouse.move(width / 2, height / 2);
      await page.mouse.wheel(0, 250);
      await expect.poll(() => panel.evaluate(node => node.scrollTop)).toBeGreaterThan(0);
    }
    const summary = panel.getByText("Music and effects", { exact: true });
    await summary.click();
    await expect(panel.getByRole("slider")).toHaveCount(7);
    const reset = panel.getByRole("button", { name: "Reset mix" });
    await reset.scrollIntoViewIfNeeded();
    await expect(reset).toBeInViewport();
    await page.screenshot({ path: info.outputPath(`audio-${width}.png`) });
    await summary.click();
    await panel.getByTestId("sign-out").scrollIntoViewIfNeeded();
    await expect(panel.getByTestId("sign-out")).toBeInViewport();
    await page.screenshot({ path: info.outputPath(`discord-${width}.png`) });
    await page.keyboard.press("Escape");
    await expect(panel).toBeHidden();
    await expect(page.locator('[data-testid="account-settings"]:focus, summary[aria-label="Account and tools"]:focus')).toBeVisible();
    await account(page);
  }
});

test("account audio synchronizes with the game volume control", async ({ browser }) => {
  test.skip(process.env.MTG_E2E_INTERACTIONS !== "1", "Requires isolated native interaction games");
  test.setTimeout(180_000);
  await withGame(browser, "combat", async ({ pages }) => {
    const table = pages.A;
    const panel = await openSettings(await table.context().newPage());
    const master = panel.getByRole("slider", { name: "Master volume" });
    await master.fill("32");
    const trigger = table.getByRole("button", { name: "Game volume, 32%" });
    await expect(trigger).toBeVisible();
    await trigger.click();
    const gameMaster = table.locator("[data-meridian-volume]").getByRole("slider", { name: "Master volume" });
    await expect(gameMaster).toHaveValue("32");
    await gameMaster.fill("47");
    await expect(master).toHaveValue("47");
  });
});

test("account audio persists, synchronizes across tabs and resets without unmuting", async ({ page, context }) => {
  const first = await openSettings(page);
  const other = await openSettings(await context.newPage());
  for (const panel of [first, other]) await panel.getByText("Music and effects", { exact: true }).click();
  const master = first.getByRole("slider", { name: "Master volume" });
  await master.fill("37");
  await first.getByRole("slider", { name: "Music volume" }).fill("19");
  await first.getByRole("slider", { name: "Combat volume" }).fill("28");
  await first.getByRole("button", { name: "Mute game audio", exact: true }).click();
  await expect(other.getByRole("slider", { name: "Master volume" })).toHaveValue("37");
  await expect(other.getByRole("slider", { name: "Music volume" })).toHaveValue("19");
  await expect(other.getByRole("button", { name: "Unmute game audio" })).toBeVisible();
  await page.reload();
  await account(page);
  await first.getByText("Music and effects", { exact: true }).click();
  await expect(first.getByRole("slider", { name: "Combat volume" })).toHaveValue("28");
  await first.getByRole("button", { name: "Reset mix" }).click();
  await expect(master).toHaveValue("60");
  await first.getByRole("button", { name: "Unmute game audio" }).click();
  await expect(other.getByRole("button", { name: "Mute game audio", exact: true })).toBeVisible();
});
