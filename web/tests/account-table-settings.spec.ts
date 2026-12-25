import { createHash } from "node:crypto";
import { expect, test, type Page } from "@playwright/test";
import type { GameLifecycle, PlayerTableSettings, Room } from "../src/api.ts";
import { evidence, startPlaytestPod } from "./support/playtest.ts";
import { openGameMenu } from "./support/startup.ts";

test("@browser-rules authenticated table preferences restore in a fresh browser context", async ({ browser, baseURL }, info) => {
  test.setTimeout(180_000);
  const { contexts, pages } = await startPlaytestPod(browser, [
    { commander: "Yargle and Multani", cards: "99 Swamp" },
    { commander: "Yargle and Multani", cards: "99 Swamp" },
  ], 327);
  const [owner, opponent] = pages;
  try {
    await owner.getByTestId("open-game-menu").click({ timeout: 15_000 });
    await owner.getByRole("button", { name: "Table settings", exact: true }).click();
    const settings = owner.getByTestId("table-settings");
    await settings.locator(":scope > summary").click();
    const settingsOwner = settings.getByRole("region", { name: "Settings owner" });
    await expect(settingsOwner).toContainText("Playtester A");
    await expect(settingsOwner).toContainText("across games on this server");
    await evidence(owner, info, "table-settings-owner-desktop");
    await owner.getByTestId("open-game-menu").click();
    const width = owner.getByRole("separator", { name: "Resize hand and action panels" });
    await expect(width).toHaveAttribute("aria-valuenow", "66");
    const persisted = owner.waitForResponse((response) => response.ok()
      && response.request().method() === "PATCH" && response.url().endsWith("/me/table-preferences"), { timeout: 20_000 });
    await width.press("Home");
    await persisted;
    await expect(width).toHaveAttribute("aria-valuenow", "35");

    const cookieState = await contexts[0].storageState();
    const tabIdentity = await owner.evaluate(() => ({
      tab: sessionStorage.getItem("commander-browser-tab"),
      room: sessionStorage.getItem("commander-room"),
    }));
    expect(tabIdentity.tab).toBeTruthy();
    expect(tabIdentity.room).toBeTruthy();
    const freshContext = await browser.newContext({ baseURL, viewport: { width: 390, height: 844 }, storageState: { cookies: cookieState.cookies, origins: [] } });
    contexts.push(freshContext);
    const fresh = await freshContext.newPage();
    await fresh.addInitScript(({ tab, room }) => {
      if (tab) sessionStorage.setItem("commander-browser-tab", tab);
      if (room) sessionStorage.setItem("commander-room", room);
    }, tabIdentity);
    await fresh.goto("/");
    await fresh.getByTestId("open-game-menu").click({ timeout: 15_000 });
    await fresh.getByRole("button", { name: "Table settings", exact: true }).click();
    const restored = fresh.getByTestId("table-settings");
    await restored.locator(":scope > summary").click();
    await expect(fresh.getByRole("separator", { name: "Resize hand and action panels" })).toHaveAttribute("aria-valuenow", "35");
    const restoredOwner = restored.getByRole("region", { name: "Settings owner" });
    await expect(restoredOwner).toContainText("Playtester A");
    await expect(restoredOwner).toBeInViewport();
    await evidence(fresh, info, "table-settings-owner-phone");

    await opponent.getByTestId("open-game-menu").click({ timeout: 15_000 });
    await opponent.getByRole("button", { name: "Table settings", exact: true }).click();
    const otherSettings = opponent.getByTestId("table-settings");
    await otherSettings.locator(":scope > summary").click();
    await expect(otherSettings.getByRole("region", { name: "Settings owner" })).toContainText("Playtester B");
    await expect(opponent.getByRole("separator", { name: "Resize hand and action panels" })).toHaveAttribute("aria-valuenow", "66");
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});

test("@browser-rules account table settings stay applied when entering another room", async ({ browser, baseURL }, info) => {
  const firstRoom = "1".repeat(32);
  const secondRoom = "2".repeat(32);
  const firstGame = "3".repeat(32);
  const secondGame = "4".repeat(32);
  const ownerId = "5".repeat(32);
  const otherId = "6".repeat(32);
  const invite = "fixture-second-room-invite";
  let secondRoomCreated = false;
  let secondReadStarted = false;
  let releaseRead = () => {};
  const heldRead = new Promise<void>((resolve) => { releaseRead = resolve; });

  async function configure(page: Page, guestId: string, seat: "A" | "B") {
    const owner = seat === "A";
    const room = (roomId: string, gameId: string): Room => ({
      room_id: roomId, owner_guest_id: ownerId, game_id: gameId, status: "active", spectator: false,
      format_profile: "commander_duel", seat_count: 2, seats: [],
    });
    const lifecycle = (gameId: string): GameLifecycle => ({
      game_id: gameId, room_id: gameId === firstGame ? firstRoom : secondRoom, format_profile: "commander_duel",
      status: "active", state_revision: 1, seat, spectator: false, role: "player", owner, can_stop: owner, can_resume: false,
      created_at: "2026-11-28T12:00:00Z", updated_at: "2026-11-28T12:00:00Z", turn_sequence: 1,
      active_player: "A", phase: "precombat_main", step: "main", pending_principals: ["pilot:A"],
      winner: null, game_over: false, draw: false, pause_reason: null, commands: 0, decisions: 0, events: 0,
      persistence: { pending: false, pending_seconds: null, last_total_seconds: null,
        last_authoritative_seconds: null, last_derived_review_seconds: null },
    });
    let account: PlayerTableSettings = { guest_id: guestId, preferences: {}, colors: null };
    await page.addInitScript((id) => sessionStorage.setItem("commander-room", id), firstRoom);
    await page.route("**/api/v1/**", async (route) => {
      const request = route.request();
      switch (new URL(request.url()).pathname) {
        case "/api/v1/system": return route.fulfill({ json: { card_data: { ready: true } } });
        case "/api/v1/me": return route.fulfill({ json: { guest: {
          guest_id: guestId, display_name: "Fixture player " + seat, expires_at: "2099-01-01",
        } } });
        case "/api/v1/me/table-preferences": {
          if (request.method() === "PATCH") {
            const update = request.postDataJSON() as PlayerTableSettings;
            expect(update.guest_id).toBe(guestId);
            account = { ...account, preferences: { ...account.preferences, ...update.preferences },
              colors: update.colors ?? account.colors };
          } else if (owner && secondRoomCreated) {
            secondReadStarted = true;
            await heldRead;
          }
          return route.fulfill({ json: account });
        }
        case "/api/v1/rooms/" + firstRoom: return route.fulfill({ json: { room: room(firstRoom, firstGame) } });
        case "/api/v1/rooms":
          expect(request.method()).toBe("POST");
          expect(owner).toBe(true);
          secondRoomCreated = true;
          return route.fulfill({ json: { room: room(secondRoom, secondGame), invite_code: invite } });
        case "/api/v1/rooms/join":
          expect(secondRoomCreated).toBe(true);
          expect(request.postDataJSON()).toEqual({ invite_code: invite, seat: "B" });
          return route.fulfill({ json: { room: room(secondRoom, secondGame) } });
        case "/api/v1/games/" + firstGame: return route.fulfill({ json: { game: lifecycle(firstGame) } });
        case "/api/v1/games/" + secondGame: return route.fulfill({ json: { game: lifecycle(secondGame) } });
        case "/api/v1/games/" + firstGame + "/room-membership":
          expect(request.method()).toBe("DELETE");
          return route.fulfill({ json: { left: true } });
        case "/api/v1/me/decks": return route.fulfill({ json: { decks: [] } });
        case "/api/v1/me/games": return route.fulfill({ json: { games: [] } });
        case "/api/v1/auth/providers": return route.fulfill({ json: { discord: false } });
        default: return route.fulfill({ status: 404, json: { detail: "Fixture route unavailable." } });
      }
    });
    await page.routeWebSocket(/\/api\/v1\/games\/[0-9a-f]{32}\/stream$/, (socket) => {
      const gameId = new URL(socket.url()).pathname.split("/")[4];
      const state = { game: { id: gameId }, players: { A: { in: 1, life: 40 }, B: { in: 1, life: 40 } },
        turn: { active: "A", phase: "precombat_main", priority: "A", seq: 1, step: "main" } };
      socket.send(JSON.stringify({ type: "projection", game: lifecycle(gameId), packet: {
        v: "3.0", mode: "full", principal: "pilot:" + seat, base: null, view_revision: 1, pkt: 1, decision: null,
        state, view: createHash("sha256").update(JSON.stringify(state)).digest("hex").slice(0, 20),
      } }));
    });
  }
  const ownerContext = await browser.newContext({ baseURL, viewport: { width: 1440, height: 880 } });
  const otherContext = await browser.newContext({ baseURL, viewport: { width: 1440, height: 880 } });
  const owner = await ownerContext.newPage();
  const other = await otherContext.newPage();
  const table = owner.locator(".game-shell[data-game-id]");
  const otherTable = other.locator(".game-shell[data-game-id]");
  const tableStyle = (shell: typeof table) => shell.evaluate((element) => {
    const style = getComputedStyle(element);
    return {
      hand: style.getPropertyValue("--hand-panel-height").trim(),
      scale: style.getPropertyValue("--card-scale").trim(),
      theme: style.getPropertyValue("--user-table-background").trim(),
      accent: style.getPropertyValue("--accent").trim(),
    };
  });
  try {
    await Promise.all([configure(owner, ownerId, "A"), configure(other, otherId, "B")]);
    const settingsPath = "/api/v1/me/table-preferences";
    const loaded = owner.waitForResponse((response) => response.ok() && response.request().method() === "GET"
      && new URL(response.url()).pathname === settingsPath);
    await Promise.all([owner.goto("/"), other.goto("/"), loaded]);
    await expect(table).toHaveAttribute("data-game-id", firstGame);
    await expect(otherTable).toHaveAttribute("data-game-id", firstGame);
    await expect.poll(() => owner.evaluate(() => sessionStorage.getItem("commander-room"))).toBe(firstRoom);

    async function saveChange(action: () => Promise<void>) {
      const saved = owner.waitForResponse((response) => response.request().method() === "PATCH"
        && new URL(response.url()).pathname === settingsPath, { timeout: 10_000 });
      const [response] = await Promise.all([saved, action()]);
      expect(response.ok(), await response.text()).toBe(true);
      return await response.json();
    }

    const cardSize = table.getByRole("slider", { name: "Table card size", exact: true });
    await expect(cardSize).toBeVisible();
    await saveChange(() => cardSize.press("ArrowRight"));
    await openGameMenu(owner);
    await owner.getByRole("button", { name: "Table settings", exact: true }).click();
    const settings = owner.getByTestId("table-settings");
    await settings.locator(":scope > summary").click();
    await saveChange(() => settings.getByRole("slider", { name: "Hand panel height", exact: true }).press("ArrowRight"));
    await settings.getByText("Table colors", { exact: true }).click();
    const saved = await saveChange(() => settings.getByRole("button", { name: "Midnight", exact: true }).click());
    expect(saved).toMatchObject({ preferences: { cardScale: 1.05, handPanelHeight: 200 },
      colors: { accent: "#a9c6ff", background: "#232b54" } });
    const firstStyle = { hand: "200px", scale: "1.05", theme: "#232b54", accent: "#a9c6ff" };
    await expect.poll(() => tableStyle(table)).toEqual(firstStyle);

    for (const page of [owner, other]) {
      await openGameMenu(page);
      await page.getByRole("group", { name: "Game menu sections" }).getByRole("button", { name: "Match", exact: true }).click();
      await page.getByRole("region", { name: "Match controls", exact: true })
        .getByRole("button", { name: "Leave room", exact: true }).click();
      await expect(page.getByRole("heading", { name: "Find your table", exact: true })).toBeVisible();
      await expect.poll(() => page.evaluate(() => sessionStorage.getItem("commander-room"))).toBeNull();
    }

    await owner.getByTestId("room-size").selectOption("2");
    await owner.getByTestId("create-room").click();
    await other.getByTestId("invite-code").fill(invite);
    await other.getByTestId("seat-select").selectOption("B");
    await other.getByTestId("join-room").click();
    await expect(table).toHaveAttribute("data-game-id", secondGame);
    await expect(otherTable).toHaveAttribute("data-game-id", secondGame);
    await expect.poll(() => owner.evaluate(() => sessionStorage.getItem("commander-room"))).toBe(secondRoom);
    await expect.poll(() => secondReadStarted).toBe(true);
    const secondStyle = await tableStyle(table);
    const otherStyle = await tableStyle(otherTable);
    await info.attach("desktop-room-settings", { body: JSON.stringify({ firstGame, firstRoom, firstStyle,
      secondGame, secondRoom, secondStyle, otherStyle }), contentType: "application/json" });
    expect(secondStyle).toEqual(firstStyle);
    expect(otherStyle).toMatchObject({ hand: "190px", scale: "1", theme: "" });

    const refreshed = owner.waitForResponse((response) => response.ok() && response.request().method() === "GET"
      && new URL(response.url()).pathname === settingsPath);
    releaseRead();
    await refreshed;
    await expect.poll(() => tableStyle(table)).toEqual(firstStyle);
  } finally {
    releaseRead();
    await Promise.all([ownerContext.close(), otherContext.close()]);
  }
});
