import { expect, test } from "@playwright/test";

test("profile style fills unset deck choices and keeps personal settings separate", async ({ page }) => {
  const guest = { guest_id: "a".repeat(32), display_name: "Alex", expires_at: "2099-01-01",
    banner_url: "/api/v1/me/appearance/media/custom/banner?v=1" };
  const bannerImage = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 1600;
    canvas.height = 480;
    canvas.getContext("2d")!.fillRect(0, 0, 1600, 480);
    return canvas.toDataURL("image/webp");
  });
  const updates: unknown[] = [];
  await page.route("**/api/v1/**", route => {
    const req = route.request();
    const send = (json: object) => route.fulfill({ json });
    switch (new URL(req.url()).pathname) {
      case "/api/v1/system": return send({ card_data: { ready: true } });
      case "/api/v1/me/appearance/media/custom/banner":
        return route.fulfill({ contentType: "image/webp", body: Buffer.from(bannerImage.split(",")[1], "base64") });
      case "/api/v1/me/games": return send({ games: [{ status: "complete", game_id: "f".repeat(32) }] });
      case "/api/v1/me": return send({ guest });
      case "/api/v1/me/presence": return send({ invites: [], available: true });
      case "/api/v1/me/table-preferences":
        if (req.method() === "PATCH") updates.push(req.postDataJSON());
        return send({ guest_id: guest.guest_id, preferences: {}, colors: null });
      case "/api/v1/me/profile": return send({ guest, games: [], stats: { games: 0, wins: 0, losses: 0, draws: 0 },
        lifetime: { completed: 0, wins: 0, losses: 0, draws: 0, pending: 0, unavailable: 0, aborted: 0, unfinished: 0 } });
      case "/api/v1/me/profile/community": return send({ profile: { public: false, id: null }, following: [] });
      default: return route.fulfill({ status: 404, json: {} });
    }
  });
  await page.setViewportSize({ width: 3440, height: 1440 });
  await page.goto("/tabletop");
  const banner = page.getByTestId("lobby-profile");
  await expect(banner.getByTestId("profile-banner-image")).toBeVisible();
  await expect(page.getByRole("region", { name: "Recent games" })).toHaveCount(0);
  const home = (await banner.boundingBox())!;
  expect(home.width).toBeLessThanOrEqual(1280);
  expect(home.width / home.height).toBeCloseTo(1600 / 480, 1);
  await page.goto("/tabletop#/profile");
  const profile = page.getByRole("region", { name: guest.display_name, exact: true });
  await expect(profile.getByTestId("profile-banner-image")).toBeVisible();
  const personal = (await banner.boundingBox())!;
  expect(personal.width).toBeCloseTo(home.width);
  expect(personal.height).toBeCloseTo(home.height);
  await expect(profile.getByRole("link", { name: /^(My decks|Practice)$/ })).toHaveCount(0);
  const defaults = page.getByRole("button", { name: "Default deck style", exact: true });
  const studio = page.getByRole("dialog", { name: "Default deck style", exact: true });
  const resultPosition = () => page.locator(".profile-results-strip").evaluate(element =>
    element.getBoundingClientRect().top + window.scrollY);
  await expect(defaults).toBeVisible();
  await expect(profile.getByRole("checkbox", { name: "Make my profile discoverable" })).toBeVisible();
  const top = await resultPosition();
  await defaults.press("Enter");
  await expect(studio).toBeVisible();
  await expect(studio.getByRole("button", { name: "Close deck style" })).toBeFocused();
  expect(await resultPosition()).toBeCloseTo(top);
  await studio.getByRole("button", { name: "Moonwake", exact: true }).click();
  await studio.getByRole("button", { name: "Character", exact: true }).click();
  await studio.getByRole("button", { name: "Iron Rook", exact: true }).click();
  await studio.getByRole("button", { name: "Save style" }).click();
  await expect(defaults).toContainText("Iron Rook · Moonwake");
  await expect(defaults).toBeFocused();
  await page.reload();
  await expect(defaults).toContainText("Iron Rook · Moonwake");
  await page.setViewportSize({ width: 390, height: 844 });
  await defaults.click();
  await expect(studio.getByRole("button", {name:"Moonwake",exact:true})).toHaveAttribute("aria-pressed", "true");
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await page.keyboard.press("Escape");
  await expect(studio).toHaveCount(0);
  await expect(defaults).toBeFocused();
  const table = page.getByRole("button", { name: "Table settings", exact: true });
  const settings = page.getByRole("dialog", { name: "Table settings", exact: true });
  await expect(profile.getByRole("checkbox", { name: "Make my profile discoverable" })).toBeVisible();
  const mobileTop = await resultPosition();
  await table.press("Enter");
  const close = settings.getByRole("button", { name: "Close table settings" });
  await expect(close).toBeFocused();
  expect(await resultPosition()).toBeCloseTo(mobileTop);
  await expect.poll(() => settings.evaluate(element => element.scrollWidth - element.clientWidth)).toBe(0);
  await settings.getByRole("combobox", { name: "Board density" }).selectOption("compact");
  await expect.poll(() => updates.length).toBe(1);
  expect(updates[0]).toMatchObject({preferences:{boardDensity:"compact"}});
  await expect.poll(() => page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  await close.click();
  await expect(table).toBeFocused();
  await table.click();
  await expect(settings).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(table).toBeFocused();
  const result = await page.evaluate(async guest => {
    const path = "/src/tabletop/deckAppearance.ts";
    const { saveLook, readLook, resolveLook, dressGame, dressRoom, rememberSource, sourceDeck, matchLook } = await import(path);
    saveLook(guest, "deck", { figure: "elf" });
    rememberSource(guest, "submitted", "submission", "deck");
    rememberSource(guest, "practice", "setup", "deck");
    dressRoom(guest, { room_id:"room",game_id:"normal",seats:[{mine:true,seat:"A",deck:{deck_id:"submission"}}] });
    dressRoom(guest, { room_id:"lobby",game_id:"follow",seats:[{mine:true,seat:"B",deck:{followed:true,deck_id:"submission"}}] });
    dressGame(guest,"practice",sourceDeck(guest,"practice","setup"));
    const applied = ["normal", "practice", "follow", "direct"].map(game => matchLook(guest,game));
    saveLook(guest, undefined, { sleeve: "Eclipse", figure: "hart" });
    const next = resolveLook(guest,"deck");
    const explicit = readLook(guest,"deck");
    const other = resolveLook("unrelated","deck");
    dressGame(guest, "normal", "deck");
    const pinned = JSON.parse(localStorage.getItem("np:meridian:looks:1:"+JSON.stringify([guest,"locked","normal"]))!);
    saveLook(guest, undefined, {});
    return { applied, next, explicit, other, pinned, reset:resolveLook(guest,"deck") };
  }, guest.guest_id);
  expect(result.applied.map(look => look.figure)).toEqual(["elf","elf","rook","rook"]);
  expect(result.applied.every(look => look.sleeve === "Moonwake")).toBe(true);
  expect(result.next).toEqual({figure:"elf",sleeve:"Eclipse"});
  expect(result.explicit).toEqual({figure:"elf"});
  expect(result.pinned.style).toBe("Moonwake");
  expect(result.other).toEqual({});
  expect(result.reset).toEqual(result.explicit);
});
