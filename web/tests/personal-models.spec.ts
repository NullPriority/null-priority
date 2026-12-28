import { expect, test, type Page } from "@playwright/test";
import { account } from "./support/accountJourney";

const models = "/api/v1/me/personal-models";
const ticket = "a".repeat(32);
const deck = { id: "b".repeat(32), name: "Cinder", commanders: ["Yargle and Multani"] };
const guest = { guest_id: "d".repeat(32), display_name: "Cedar", discord_linked: true, expires_at: "2099-01-01" };
const roomId = "e".repeat(32);
const device = "f".repeat(32);

async function fixture(page: Page, paired = false, host = true) {
  let active = paired;
  let pending = false;
  let seat = false;
  let task = "";
  const room = () => ({
    room_id: roomId, owner_guest_id: host ? guest.guest_id : "7".repeat(32), status: "open", game_id: null,
    format_profile: "commander_duel", seat_count: 2, spectator: !host && seat, visibility: "invite",
    seats: [
      { seat: "A", guest_id: host ? guest.guest_id : "7".repeat(32), display_name: host ? "Cedar" : "Maple",
        mine: host, ready: false, deck: null },
      { seat: "B", guest_id: seat || host ? null : guest.guest_id, display_name: seat ? "Personal pilot B" : host ? null : "Cedar",
        mine: !host && !seat, ready: seat, deck: seat ? { deck_id: "9".repeat(32), name: deck.name,
          format_legality: { status: "legal", issues: [], issue_count: 0 } } : null,
        codex: seat, personal_pilot: seat, personal_mine: seat, personal_delegated: !host && seat },
    ],
  });
  await page.addInitScript(() => { document.cookie = "commander_csrf=mock; Path=/"; });
  await page.route("**/api/v1/**", async route => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const ok = (json: object) => route.fulfill({ json });
    switch (path) {
      case "/api/v1/system": return ok({ card_data: { ready: true } });
      case "/api/v1/me": return ok({ guest });
      case "/api/v1/auth/providers": return ok({ discord: true });
      case "/api/v1/me/games": return ok({ games: [] });
      case "/api/v1/me/presence": return ok({ available: true, invites: [] });
      case "/api/v1/me/table-preferences": return ok({ guest_id: guest.guest_id, preferences: {}, colors: null });
      case "/api/v1/me/decks": return ok({ decks: [deck] });
      case "/api/v1/me/decks/" + deck.id:
        return ok({ summary: deck, deck: { ...deck, entries: [] }, card_details: {}, primer: null });
      case "/api/v1/me/decks/" + deck.id + "/primer":
        if (request.method() === "PUT") {
          expect(request.postDataJSON()).toEqual({ markdown: "# Opening plays", visibility: "private" });
          return ok(request.postDataJSON());
        }
        return ok({ markdown: "", visibility: "private" });
      case "/api/v1/me/deck-editor/codex": return ok({ review: false, primer: false });
      case "/api/v1/rooms/" + roomId: return ok({ room: room() });
      case "/api/v1/rooms/" + roomId + "/codex-seats": return ok({ enabled: false, models: [] });
      case models:
        if (request.method() === "POST") {
          pending = true;
          return ok({ id: device, credential: "fixture-secret" });
        }
        return ok({
          eligible: true, local_artwork: false, room_id: seat ? roomId : null, ticket: seat ? ticket : null,
          task: task ? { id: ticket, kind: task, deck_id: deck.id } : null,
          devices: active || pending ? [{
            id: device, current: true, ready: active, name: "My model", confirm: false, seat: seat ? "B" : null,
          }] : [],
        });
      case models + "/" + device + "/confirm":
        expect(request.postDataJSON()).toEqual({ code: "123456" });
        active = true;
        pending = false;
        return ok({ connected: true });
      case models + "/" + device:
        expect(request.method()).toBe("DELETE");
        active = false;
        return ok({ removed: true });
      case models + "/seats":
        expect(request.postDataJSON()).toEqual({ room_id: roomId, seat: "B", deck_id: deck.id, replace_own_seat: !host });
        seat = true;
        return ok({ room: room(), ticket });
      case models + "/reclaim":
        expect(request.postDataJSON()).toEqual({ room_id: roomId, seat: "B", submitted: "9".repeat(32) });
        seat = false;
        return ok({ room: room() });
      case models + "/tasks":
        expect(request.postDataJSON()).toMatchObject({ deck_id: deck.id });
        task = request.postDataJSON().kind;
        return ok({ ticket });
      case models + "/tasks/" + ticket:
        if (request.method() === "DELETE") task = "";
        return ok({ result: task === "primer" ? "# Opening plays" : "Review the land count." });
      default: return route.fulfill({ status: 404, json: {} });
    }
  });
}

test("@browser-lifecycle a linked player pairs a private model and can forget it", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await fixture(page);
  await page.goto("/");
  await account(page);
  await page.getByText("Personal AI", { exact: true }).click();
  await page.getByRole("button", { name: "Pair my model" }).click();
  await expect(page.getByLabel("server URL", { exact: true })).toHaveValue(/\/api\/v1\/mcp$/);
  const prompt = await page.getByLabel("setup prompt", { exact: true }).inputValue();
  expect(prompt).toContain("connect");
  expect(prompt).not.toContain("fixture-secret");
  expect(await page.content()).not.toContain("fixture-secret");
  const stored = await page.evaluate(() => JSON.stringify([sessionStorage, localStorage]));
  expect(stored).not.toContain("fixture-secret");
  await page.getByLabel("Confirmation code").fill("123456");
  await page.getByRole("button", { name: "Confirm pairing" }).click();
  await expect(page.getByText("Personal AI · connected")).toBeVisible();
  await expect(page.getByLabel("token", { exact: true })).toHaveCount(0);
  await page.getByRole("button", { name: "Remove My model" }).click();
  await expect(page.getByRole("button", { name: "Pair my model" })).toBeVisible();
});

for (const paired of [false, true]) {
  test("@browser-lifecycle personal tooling follows pairing without any local Codex permission " + paired, async ({ page }) => {
    await fixture(page, paired);
    await page.goto("/#/decks/" + deck.id);
    await expect(page.getByRole("region", { name: "Deck workspace", exact: true })).toBeVisible();
    await expect(page.getByRole("link", { name: "Artwork", exact: true })).toHaveCount(paired ? 1 : 0);
    const tools = page.getByText("Review or write a primer with my model");
    await expect(tools).toHaveCount(paired ? 1 : 0);
    if (paired) {
      await tools.click();
      await page.getByRole("button", { name: "Prepare prompt" }).click();
      await expect(page.getByText("Review the land count.")).toBeVisible();
      const download = page.waitForEvent("download");
      await page.getByRole("button", { name: "Download Markdown" }).click();
      expect((await download).suggestedFilename()).toEqual("deck-review.md");
      await page.getByRole("button", { name: "Clear task and result" }).click();
      await expect(page.getByText("Review the land count.")).toHaveCount(0);
    }
    await page.addInitScript(id => sessionStorage.setItem("commander-room", id), roomId);
    await page.goto("/");
    await expect(page.getByText("Cedar", { exact: true }).first()).toBeVisible();
    const pilot = page.getByText("Use my model", { exact: true });
    await expect(pilot).toHaveCount(paired ? 1 : 0);
    await expect(page.getByText("Add Codex", { exact: true })).toHaveCount(0);
    if (paired) {
      await pilot.click();
      await page.locator(".personal-model").getByLabel("Saved deck").selectOption(deck.id);
      await page.getByRole("button", { name: "Assign pilot" }).click();
      const prompt = await page.getByLabel("prompt", { exact: true }).inputValue();
      expect(prompt).toContain(ticket);
      expect(prompt).toContain("Pilot seat B");
      expect(prompt).not.toContain("fixture-secret");
    }
  });
}

test("@browser-lifecycle a nonhost can delegate and reclaim only their seat on mobile", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await fixture(page, true, false);
  await page.addInitScript(id => sessionStorage.setItem("commander-room", id), roomId);
  await page.goto("/");
  await page.getByText("Use my model", { exact: true }).click();
  const panel = page.locator(".personal-model");
  await expect(panel.getByText("Your seat · B")).toBeVisible();
  await expect(panel.getByRole("combobox")).toHaveCount(1);
  await panel.getByLabel("Saved deck").selectOption(deck.id);
  await panel.getByRole("button", { name: "Replace my seat and watch" }).click();
  await expect(panel.getByLabel("prompt", { exact: true })).toHaveValue(/Pilot seat B/);
  await expect(page.getByTestId("seat-B")).toContainText("Your AI");
  expect(await panel.evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1);
  await panel.getByRole("button", { name: "Reclaim my seat" }).click();
  await expect(page.getByTestId("seat-B")).toContainText("Cedar");
  await expect(panel.getByRole("button", { name: "Reclaim my seat" })).toHaveCount(0);
});

test("@browser-lifecycle a personal primer stays private and unsaved until approved", async ({ page }) => {
  await fixture(page, true);
  await page.goto("/#/decks/" + deck.id);
  await page.getByText("Review or write a primer with my model").click();
  await page.getByRole("combobox", { name: "Task", exact: true }).selectOption("primer");
  await page.getByRole("button", { name: "Prepare prompt" }).click();
  await page.getByRole("button", { name: "Replace primer draft" }).click();
  await expect(page.getByLabel("Primer Markdown")).toHaveValue("# Opening plays");
  await expect(page.getByLabel("Primer visibility")).toHaveValue("private");
  const saved = page.waitForRequest(req => req.method() === "PUT" && req.url().endsWith("/primer"));
  await page.getByRole("button", { name: "Save primer" }).click();
  expect((await saved).postDataJSON()).toEqual({ markdown: "# Opening plays", visibility: "private" });
});
