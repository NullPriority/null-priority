import { expect, test } from "@playwright/test";

test("Campaign keeps the current lobby owner through direct entry and reload", async ({ page }) => {
  test.skip(process.env.MTG_CAMPAIGN_LIVE !== "1", "Requires the pinned card database");
  test.setTimeout(180000);
  let created = 0;
  page.on("request", request => {
    if (request.method() === "POST" && new URL(request.url()).pathname === "/api/v1/guests") created++;
  });
  await page.goto("/tabletop");
  await page.getByTestId("display-name").fill("Vale Runner");
  await page.getByTestId("create-guest").click();
  const profile = page.getByTestId("lobby-profile");
  const adventure = page.getByRole("link", { name: "Play a bot", exact: true });
  await expect(page.locator('a[href="#/campaign"]')).toHaveCount(0);
  await expect(profile).toBeVisible();
  await expect(adventure).toBeVisible();
  for (const [width, height] of [[1920, 1080], [1366, 768], [1024, 768], [390, 844]]) {
    await page.setViewportSize({ width, height });
    const a = (await profile.boundingBox())!, b = (await adventure.boundingBox())!;
    if (width >= 1000) {
      expect(a.x + a.width).toBeLessThan(b.x);
      expect(Math.abs(a.y - b.y)).toBeLessThan(1);
      expect(Math.abs(a.height - b.height)).toBeLessThan(1);
    } else expect(a.y + a.height).toBeLessThan(b.y);
    expect(b.x + b.width).toBeLessThanOrEqual(width + 1);
    if (process.env.MTG_TABLETOP_EVIDENCE_DIR) {
      await page.screenshot({ path: process.env.MTG_TABLETOP_EVIDENCE_DIR + "/lobby-" + width + ".png" });
    }
  }
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.goto("/campaign");
  const account = page.getByTestId("campaign-player");
  await expect(account).toContainText("Vale Runner");
  await expect(account).toContainText("Guest");
  await expect(page.getByLabel("Guest name", { exact: true })).toHaveCount(0);
  const pending = page.waitForResponse(response => new URL(response.url()).pathname === "/api/v1/campaign" &&
    response.request().method() === "POST" && response.request().postDataJSON().action.op === "new");
  await page.getByRole("button", { name: "Begin campaign" }).click();
  const save = await (await pending).json();
  expect(save.campaign_id).toBeTruthy();
  const nav = page.getByRole("navigation", { name: "Campaign" });
  await expect(nav).toBeVisible({ timeout: 60000 });
  for (const address of ["/campaign", "/#/campaign"]) {
    await page.goto("about:blank");
    const read = page.waitForResponse(response => new URL(response.url()).pathname === "/api/v1/campaign" &&
      response.request().method() === "GET");
    await page.goto(address);
    await expect(nav).toBeVisible({ timeout: 60000 });
    expect((await (await read).json()).campaign_id).toEqual(save.campaign_id);
    await expect(account).toContainText("Vale Runner");
  }
  expect(created).toBe(1);
});
