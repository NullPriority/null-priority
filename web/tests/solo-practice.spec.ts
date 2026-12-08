import { expect, test, type Page } from "@playwright/test";
import { clickMove, projectedPacket } from "./support/playtest";
import { openGameMenu } from "./support/startup";

async function enter(page: Page, name: string) {
  await page.goto("/");
  await page.getByTestId("display-name").fill(name);
  await page.getByTestId("create-guest").click();
  await expect(page.getByRole("heading", { name: "Find your table", exact: true })).toBeVisible();
}

async function practiceGame(page: Page, gameId: string) {
  return page.evaluate(async (id) => {
    const module = "/src/api.ts";
    const { api } = await import(module);
    return (await api.game(id)).game;
  }, gameId);
}

async function openingHand(page: Page) {
  const packet = await projectedPacket(page);
  expect(packet.principal).toBe("pilot:A");
  expect(packet.decision?.kind).toBe("mulligan.declare");
  expect(packet.decision?.actor).toBe("A");
  return packet.state.players.A.hand.map((row: { n: string }) => row.n) as string[];
}

async function returnToLobby(page: Page) {
  await openGameMenu(page);
  await page.getByRole("button", { name: "Return to practice", exact: true }).click();
  await expect(page.getByRole("region", { name: "Solo practice" })).toBeVisible();
}

test("@browser-lifecycle solo practice reopens one saved run and can repeat its opening", async ({ browser }) => {
  test.setTimeout(180_000);
  const [ownerContext, outsiderContext] = await Promise.all([
    browser.newContext({ viewport: { width: 1440, height: 840 } }), browser.newContext(),
  ]);
  try {
    for (const context of [ownerContext, outsiderContext]) {
      await context.route("**/api/v1/cards/*/image?*", (route) => route.abort());
    }
    const [owner, outsider] = await Promise.all([ownerContext.newPage(), outsiderContext.newPage()]);
    await Promise.all([enter(owner, "Practice owner"), enter(outsider, "Practice outsider")]);
    await owner.evaluate(async () => {
      const module = "/src/api.ts";
      const { api } = await import(module);
      await api.saveDeckDraft({
        name: "Practice draft",
        primer: { markdown: "## Opening hand\n\nPlan an early attacker.\n\n## Tutor targets\n\nFind Plains with Evolving Wilds.", visibility: "private" },
        entries: [
          { name: "Adeline, Resplendent Cathar", quantity: 1, board: "commander" },
          { name: "Plains", quantity: 96, board: "mainboard" },
          { name: "Ash Barrens", quantity: 1, board: "mainboard" },
          { name: "Command Tower", quantity: 1, board: "mainboard" },
          { name: "Evolving Wilds", quantity: 1, board: "mainboard" },
        ],
      });
    });
    await owner.reload();
    await owner.getByRole("link", { name: "Practice", exact: true }).click();
    const panel = owner.getByRole("region", { name: "Solo practice" });
    await panel.getByLabel("Saved deck").selectOption({ label: "Practice draft" });
    await panel.getByLabel("Setup name").fill("A repeatable opening");
    await panel.getByLabel("First to play").selectOption("B");
    const started = owner.waitForResponse((response) =>
      response.request().method() === "POST" && /\/practice\/setups\/[0-9a-f]+\/start$/.test(new URL(response.url()).pathname));
    await panel.getByRole("button", { name: "Save setup and start" }).click();
    const response = await started;
    expect(response.status(), await response.text()).toBe(201);
    const { game_id: gameId, room_id: roomId } = await response.json();
    const gameShell = owner.locator(".game-shell");
    await expect(gameShell).toHaveAttribute("data-game-id", gameId);
    await expect(owner.getByTestId("action-keep")).toBeVisible();
    const libraryButton = owner.getByTestId("zone-A-library");
    await expect(gameShell.getByRole("button", { name: "Primer", exact: true })).toHaveCount(0);
    await libraryButton.click();
    const primer = owner.getByRole("dialog", { name: "Your library" });
    await primer.getByRole("button", { name: "Primer", exact: true }).click();
    await primer.getByRole("navigation", { name: "Primer contents" }).getByRole("button", { name: "Tutor targets" }).click();
    await expect(primer.getByRole("heading", { name: "Tutor targets" })).toBeFocused();
    await expect(primer.getByText("Find Plains with Evolving Wilds.")).toBeVisible();
    await owner.keyboard.press("Escape");
    await expect(libraryButton).toBeFocused();
    const firstOpening = await openingHand(owner);
    expect(firstOpening).toHaveLength(7);
    const current = await practiceGame(owner, gameId);
    expect(current.practice).toMatchObject({ name: "A repeatable opening", blocked: false });
    expect(current.commands).toBe(1);
    expect(await owner.evaluate(() => sessionStorage.getItem("commander-room"))).toBe(roomId);

    const outside = await outsider.evaluate(async ({ gameId, setupId }) => {
      const module = "/src/api.ts";
      const { request, ApiError } = await import(module);
      async function status(path: string, method = "GET") {
        try {
          await request(path, { method });
          return 200;
        } catch (error) {
          if (error instanceof ApiError) return error.status;
          throw error;
        }
      }
      return {
        game: await status("/api/v1/games/" + gameId),
        watch: await status("/api/v1/games/" + gameId + "/spectator-requests", "POST"),
        start: await status("/api/v1/me/practice/setups/" + setupId + "/start", "POST"),
        discovery: await request<{ games: unknown[] }>("/api/v1/public/games/" + gameId),
        byOwner: await request<{ setups: unknown[]; runs: unknown[] }>("/api/v1/me/practice"),
      };
    }, { gameId, setupId: current.practice.setup_id });
    expect([403, 404]).toContain(outside.game);
    expect(outside.watch).toBe(404);
    expect(outside.start).toBe(404);
    expect(outside.discovery.games).toEqual([]);
    expect(outside.byOwner).toEqual({ setups: [], runs: [] });

    await openGameMenu(owner);
    await owner.getByTestId("stop-game").click();
    await expect(owner.getByTestId("game-status")).toHaveText("Paused");
    await owner.reload();
    await expect(gameShell).toHaveAttribute("data-game-id", gameId);
    await expect(owner.getByTestId("game-status")).toHaveText("Paused");
    await returnToLobby(owner);
    await panel.getByRole("button", { name: "Resume practice", exact: true }).click();
    await expect(gameShell).toHaveAttribute("data-game-id", gameId);
    await openGameMenu(owner);
    await owner.getByTestId("resume-game").click();
    await expect(owner.getByTestId("action-keep")).toBeVisible();
    expect(await openingHand(owner)).toEqual(firstOpening);
    expect((await practiceGame(owner, gameId)).commands).toBe(current.commands);

    await returnToLobby(owner);
    await panel.getByRole("button", { name: "Start again", exact: true }).click();
    await expect(gameShell).not.toHaveAttribute("data-game-id", gameId);
    await expect(owner.getByTestId("action-keep")).toBeVisible();
    expect(await openingHand(owner)).toEqual(firstOpening);
    const autoPass = owner.getByTestId("auto-pass-toggle");
    if (await autoPass.getAttribute("aria-pressed") === "true") await autoPass.click();
    await expect(autoPass).toHaveAttribute("aria-pressed", "false");
    const humanCommands: string[] = [];
    owner.on("request", (sent) => {
      if (sent.method() === "POST" && new URL(sent.url()).pathname.endsWith("/commands")) {
        humanCommands.push(sent.postDataJSON().action_id);
      }
    });
    await clickMove(owner, owner.getByTestId("action-keep"));
    await expect.poll(async () => {
      const decision = (await projectedPacket(owner)).decision;
      return [decision?.kind, decision?.actor];
    }).toEqual(["priority", "A"]);
    expect(humanCommands).toEqual(["keep"]);
  } finally {
    await Promise.all([ownerContext.close(), outsiderContext.close()]);
  }
});
