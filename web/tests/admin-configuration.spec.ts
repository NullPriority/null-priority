import { expect, test, type Page } from "@playwright/test";

const permissions = ["admin.manage_roles", "account.read", "match.pause", "match.resume"];
const path = "/api/v1/admin/configuration";

async function configuration(page: Page, access = permissions) {
  const fixture = {
    access, reads: 0, writes: [] as unknown[],
    settings: { lobby_idle_minutes: 60, game_idle_minutes: 60, revision: 0 },
  };
  await page.route("**/api/v1/**", route => {
    const request = route.request();
    const reply = (json: object, status = 200) => route.fulfill({ json, status });
    switch (new URL(request.url()).pathname) {
      case "/api/v1/system": return reply({ card_data: { ready: true } });
      case "/api/v1/me": return reply({ guest: { guest_id: "d".repeat(32), display_name: "Operator", expires_at: "2099-01-01" } });
      case "/api/v1/me/permissions": return reply({ permissions: fixture.access, has_match_roles: true });
      case "/api/v1/admin": return reply({ permissions: [], roles: [], accounts: [] });
      case path: {
        if (request.method() === "GET") {
          fixture.reads++;
          return reply(fixture.settings);
        }
        expect(request.method()).toBe("PUT");
        const body = request.postDataJSON();
        fixture.writes.push(body);
        if (!permissions.every(key => fixture.access.includes(key))) return reply({ detail: "Access denied" }, 403);
        if (body.revision !== fixture.settings.revision) return reply({ detail: "Stale revision" }, 409);
        fixture.settings = { ...body, revision: body.revision + 1 };
        return reply(fixture.settings);
      }
      default: return reply({ decks: [], preferences: {} });
    }
  });
  return fixture;
}

test("@browser-lifecycle Configuration edits idle timers independently and reloads after a conflict", async ({ page }) => {
  const fixture = await configuration(page);
  await page.goto("/tabletop#/admin/permissions");
  const tab = page.getByRole("navigation", {name:"Administration"}).getByRole("link", {name:"Configuration"});
  await expect(tab).toHaveAttribute("href", "#/admin/configuration");
  await tab.click();
  await expect(tab).toHaveAttribute("aria-current", "page");
  const lobby = page.getByRole("spinbutton", {name:"Disband open lobbies"});
  const game = page.getByRole("spinbutton", {name:"Pause active games"});
  const save = page.getByRole("button", {name:"Save changes"});
  await expect(lobby).toHaveValue("60");
  await expect(game).toHaveValue("60");
  await expect(save).toBeDisabled();
  for (const width of [1366, 360]) {
    await page.setViewportSize({ width, height: 768 });
    await expect(page.getByRole("heading", {name:"Idle timeouts"})).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
    if (process.env.MTG_TABLETOP_EVIDENCE_DIR) {
      await page.screenshot({ path: process.env.MTG_TABLETOP_EVIDENCE_DIR + "/configuration-" + width + ".png", fullPage: true });
    }
  }
  for (const value of ["", "0", "1.5", "10081"]) {
    await lobby.fill(value);
    await expect(save).toBeDisabled();
    await expect(page.getByRole("alert")).toContainText("whole minutes");
  }
  await lobby.fill("15");
  await expect(page.getByText(/next check/)).toBeVisible();
  await save.click();
  await expect(page.getByText("Idle timeouts saved.")).toBeVisible();
  await game.fill("120");
  await game.press("Enter");
  await expect(page.getByText("Idle timeouts saved.")).toBeVisible();
  expect(fixture.writes).toEqual([
    { lobby_idle_minutes: 15, game_idle_minutes: 60, revision: 0 },
    { lobby_idle_minutes: 15, game_idle_minutes: 120, revision: 1 },
  ]);
  await page.reload();
  await expect(lobby).toHaveValue("15");
  await expect(game).toHaveValue("120");
  fixture.settings = { lobby_idle_minutes: 90, game_idle_minutes: 120, revision: 3 };
  await game.fill("30");
  await save.click();
  await expect(page.getByRole("alert")).toContainText("changed elsewhere");
  await expect(game).toBeDisabled();
  await page.getByRole("button", {name:"Reload saved values"}).click();
  await expect(lobby).toHaveValue("90");
  await expect(game).toHaveValue("120");
  expect(fixture.writes).toHaveLength(3);
});

test("@browser-lifecycle Configuration requires both global pause and resume rights on entry and save", async ({ page }) => {
  const fixture = await configuration(page, permissions.filter(key => key !== "match.resume"));
  await page.goto("/#/admin/configuration");
  const denied = page.getByText("You don’t have access to configuration.");
  const tab = page.getByRole("link", {name:"Configuration"});
  await expect(denied).toBeVisible();
  await expect(tab).toHaveCount(0);
  expect(fixture.reads).toBe(0);
  fixture.access = permissions;
  await page.reload();
  const game = page.getByRole("spinbutton", {name:"Pause active games"});
  await game.fill("90");
  fixture.access = permissions.filter(key => key !== "match.pause");
  await page.getByRole("button", {name:"Save changes"}).click();
  await expect(denied).toBeVisible();
  await expect(tab).toHaveCount(0);
  await expect(game).toHaveCount(0);
  expect(fixture.writes).toHaveLength(1);
});
