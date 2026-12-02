import { expect, test } from "@playwright/test";
import { evidence, startPlaytestPod } from "./support/playtest";
import { openGameMenu, startRoomGame } from "./support/startup";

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

test("@browser-rules account table settings stay applied when entering another room", async ({ browser }, info) => {
  test.setTimeout(180_000);
  const commander = "Yargle and Multani";
  const deck = { commander, cards: "99 Swamp" };
  const { contexts, pages: [owner, other] } = await startPlaytestPod(browser, [deck, deck], 483, { width: 1366, height: 768 });
  let releaseRead = () => {};
  const heldRead = new Promise<void>((resolve) => { releaseRead = resolve; });
  const table = owner.locator(".game-shell[data-game-id]");
  const otherTable = other.locator(".game-shell[data-game-id]");
  const tableStyle = async (shell: typeof table) => shell.evaluate((element) => {
    const style = getComputedStyle(element);
    return {
      hand: style.getPropertyValue("--hand-panel-height").trim(),
      scale: style.getPropertyValue("--card-scale").trim(),
      theme: style.getPropertyValue("--user-table-background").trim(),
      accent: style.getPropertyValue("--accent").trim(),
    };
  });
  try {
    const firstGame = await table.getAttribute("data-game-id");
    const firstRoom = await owner.evaluate(() => sessionStorage.getItem("commander-room"));
    expect(firstGame).toBeTruthy();
    expect(firstRoom).toBeTruthy();

    async function saveChange(action: () => Promise<void>) {
      const saved = owner.waitForResponse((response) => response.request().method() === "PATCH"
        && new URL(response.url()).pathname === "/api/v1/me/table-preferences");
      await action();
      const response = await saved;
      expect(response.ok(), await response.text()).toBe(true);
      return await response.json();
    }

    await saveChange(() => owner.getByRole("slider", { name: "Table card size", exact: true }).press("ArrowRight"));
    await openGameMenu(owner);
    await owner.getByRole("button", { name: "Table settings", exact: true }).click();
    const settings = owner.getByTestId("table-settings");
    await settings.locator(":scope > summary").click();
    await saveChange(() => settings.getByRole("slider", { name: "Hand panel height" }).press("ArrowRight"));
    await settings.getByText("Table colors", { exact: true }).click();
    const saved = await saveChange(() => settings.getByRole("button", { name: "Midnight", exact: true }).click());
    expect(saved).toMatchObject({ preferences: { cardScale: 1.05, handPanelHeight: 200 },
      colors: { accent: "#a9c6ff", background: "#232b54" } });
    const firstStyle = { hand: "200px", scale: "1.05", theme: "#232b54", accent: "#a9c6ff" };
    await expect.poll(() => tableStyle(table)).toEqual(firstStyle);

    // Let either room render while any new account read is still pending.
    await owner.route("**/api/v1/me/table-preferences", async (route) => {
      if (route.request().method() === "GET") await heldRead;
      await route.continue();
    });
    for (const page of [owner, other]) {
      await openGameMenu(page);
      await page.getByRole("button", { name: "Leave room", exact: true }).click();
      await expect(page.getByRole("heading", { name: "Find your table" })).toBeVisible();
      await page.setViewportSize({ width: 1920, height: 1080 });
    }
    await owner.getByTestId("room-size").selectOption("2");
    await owner.getByTestId("create-room").click();
    const invite = await owner.getByTestId("room-invite").textContent();
    const secondRoom = await owner.evaluate(() => sessionStorage.getItem("commander-room"));
    expect(invite).toBeTruthy();
    expect(secondRoom).toBeTruthy();
    expect(secondRoom).not.toBe(firstRoom);
    await other.getByTestId("invite-code").fill(invite!);
    await other.getByTestId("seat-select").selectOption("B");
    await other.getByTestId("join-room").click();
    await Promise.all([owner, other].map(async (page) => {
      await page.getByTestId("deck-paste-toggle").click();
      await page.getByTestId("deck-name").fill("Second room settings witness");
      await page.getByTestId("commander-name").fill(commander);
      await page.getByTestId("deck-list").fill(deck.cards);
      await page.getByTestId("submit-deck").click();
      await expect(page.getByRole("button", { name: "Change deck", exact: true })).toBeVisible();
    }));
    await startRoomGame(owner);
    await expect(table).toBeVisible();
    const secondGame = await table.getAttribute("data-game-id");
    expect(secondGame).not.toBe(firstGame);
    await expect(otherTable).toHaveAttribute("data-game-id", secondGame!);
    const secondStyle = await tableStyle(table);
    await info.attach("desktop-room-settings", { body: JSON.stringify({ firstGame, firstRoom, firstStyle,
      secondGame, secondRoom, secondStyle, otherStyle: await tableStyle(otherTable) }), contentType: "application/json" });
    expect(secondStyle).toEqual(firstStyle);
    expect(await tableStyle(otherTable)).toMatchObject({ hand: "190px", scale: "1", theme: "" });
    releaseRead();
    await expect.poll(() => tableStyle(table)).toEqual(firstStyle);
  } finally {
    releaseRead();
    await Promise.all(contexts.map((context) => context.close()));
  }
});
