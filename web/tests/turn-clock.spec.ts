import { execFile } from "node:child_process";
import path from "node:path";
import { promisify } from "node:util";
import { expect, test, type Page } from "@playwright/test";
import { clickMove, projectedPacket } from "./support/playtest";
import { driveUntil } from "./support/progress";
import { openGameMenu, startRoomGame } from "./support/startup";

const execFileAsync = promisify(execFile);

async function enter(page: Page, name: string, route = "/") {
  await page.goto(route);
  await page.getByTestId("display-name").fill(name);
  await page.getByTestId("create-guest").click();
  await expect(page.getByRole("heading", { name: "Find your table", exact: true })).toBeVisible();
  await page.evaluate(async () => {
    const module = "/src/api.ts";
    const { api } = await import(module);
    const { guest_id: guest } = await api.tableSettings();
    await api.updateTableSettings(guest, { preferences: { autoPass: false } });
  });
}

async function deck(page: Page, commander: string, land: string) {
  await page.getByTestId("deck-paste-toggle").click();
  await page.getByTestId("deck-name").fill("Clock test deck");
  await page.getByTestId("commander-name").fill(commander);
  await page.getByTestId("deck-list").fill("Commander:\n1 " + commander + "\n\nMainboard:\n99 " + land);
  await page.getByTestId("submit-deck").click();
  await page.getByRole("button", { name: "Save as private", exact: true }).click();
  await expect(page.getByRole("button", { name: "Change deck", exact: true })).toBeVisible();
}

async function game(page: Page, gameId: string) {
  return page.evaluate(async (id) => {
    const module = "/src/api.ts";
    const { api } = await import(module);
    return (await api.game(id)).game;
  }, gameId);
}

async function clockControl(page: Page, button: string, operation: string) {
  const reply = page.waitForResponse((response) =>
    response.request().method() === "POST" && new URL(response.url()).pathname.endsWith("/turn-clock")
    && response.request().postDataJSON().operation === operation);
  await page.getByRole("button", { name: button, exact: true }).click();
  const response = await reply;
  expect(response.ok(), await response.text()).toBe(true);
  return (await response.json()).turn_clock;
}

test("@browser-lifecycle informational turn clock follows actual turns and preserves exact replay", async ({ browser }, info) => {
  test.setTimeout(180_000);
  const contexts = await Promise.all(Array.from({ length: 3 }, () => browser.newContext({ viewport: { width: 1440, height: 820 } })));
  try {
    for (const context of contexts) await context.route("**/api/v1/cards/*/image?*", (route) => route.abort());
    const [host, pilot, viewer] = await Promise.all(contexts.map((context) => context.newPage()));
    await Promise.all([enter(host, "Clock host"), enter(pilot, "Clock pilot")]);
    await host.getByTestId("room-size").selectOption("2");
    await host.getByLabel("Table visibility").selectOption("public");
    await host.getByTestId("create-room").click();
    const invite = await host.getByTestId("room-invite").textContent();
    expect(invite).toBeTruthy();
    await pilot.getByTestId("invite-code").fill(invite!);
    await pilot.getByTestId("seat-select").selectOption("B");
    await pilot.getByTestId("join-room").click();
    await Promise.all([deck(host, "Yargle and Multani", "Swamp"), deck(pilot, "Adeline, Resplendent Cathar", "Plains")]);
    await startRoomGame(host);
    await expect(host.getByTestId("connection-label")).toHaveText("Connected");
    const gameId = (await host.locator(".game-shell").getAttribute("data-game-id"))!;
    const clock = (page: Page) => page.getByTestId("turn-clock");
    await expect(clock(host)).toHaveCount(0);
    await openGameMenu(host);
    await host.getByText("Turn clock", { exact: true }).click();
    await host.getByLabel("Turn length (seconds)").fill("1");
    const armed = await clockControl(host, "Enable turn clock", "configure");
    expect(armed).toMatchObject({ turn_sequence: 0, status: "waiting", remaining_ms: 1000 });
    await expect(clock(host)).toContainText("Clock starts next turn");
    await host.getByTestId("open-game-menu").click();

    await enter(viewer, "Clock observer", "/#/public");
    const clockGame = viewer.getByRole("listitem").filter({ hasText: "Hosted by Clock host" });
    await clockGame.getByRole("button", { name: "Watch game", exact: true }).click();
    await expect(viewer.getByTestId("watch-mode")).toBeVisible();
    await expect(clock(viewer)).toContainText("Clock starts next turn");
    await openGameMenu(viewer);
    await expect(viewer.getByText("Turn clock", { exact: true })).toHaveCount(0);
    expect(await viewer.evaluate(async (id) => {
      const module = "/src/api.ts";
      const { request, ApiError } = await import(module);
      try {
        await request("/api/v1/games/" + id + "/turn-clock", {
          method: "POST", body: JSON.stringify({ operation: "disable", expected_turn_sequence: 0 }),
        });
        return 200;
      } catch (error) {
        if (error instanceof ApiError) return error.status;
        throw error;
      }
    }, gameId)).toBe(403);

    for (const page of [host, pilot]) await clickMove(page, page.getByTestId("action-keep"));
    const first = await game(host, gameId);
    expect(first.turn_sequence).toBe(1);
    await expect(clock(pilot)).toContainText("Seat A");
    await expect(clock(viewer)).toContainText("Time elapsed");
    await expect(host.getByTestId("game-status")).toHaveText("In progress");
    const afterExpiry = await game(host, gameId);
    expect(afterExpiry).toMatchObject({
      state_revision: first.state_revision, commands: first.commands, status: "active",
      turn_clock: { status: "elapsed", remaining_ms: 0, turn_sequence: 1 },
    });
    expect((await projectedPacket(host)).state.players.A.in).toBe(1);
    expect((await projectedPacket(host)).state.players.B.in).toBe(1);

    await openGameMenu(host);
    const extended = await clockControl(host, "Extend 30 seconds", "extend");
    expect(extended).toMatchObject({ status: "running", turn_sequence: 1 });
    expect(extended.remaining_ms).toBeGreaterThan(20_000);
    const paused = await clockControl(host, "Pause clock", "pause");
    expect(paused).toMatchObject({ status: "paused", manual_paused: true, turn_sequence: 1 });
    await expect(clock(viewer)).toContainText("Clock paused");
    expect(await game(host, gameId)).toMatchObject({ state_revision: first.state_revision, commands: first.commands });

    await host.getByTestId("stop-game").click();
    await expect(host.getByTestId("game-status")).toHaveText("Paused");
    const held = await clockControl(host, "Resume clock", "resume");
    expect(held).toMatchObject({ status: "paused", manual_paused: false, game_paused: true, remaining_ms: paused.remaining_ms });
    await openGameMenu(pilot);
    await pilot.getByTestId("resume-game").click();
    await expect(host.getByTestId("game-status")).toHaveText("In progress");
    await expect(clock(host)).not.toContainText("Clock paused");
    await host.getByTestId("open-game-menu").click();
    await pilot.getByTestId("open-game-menu").click();

    await driveUntil([host, pilot], async () => (await projectedPacket(host)).state.turn.seq > 1, info, {
      label: "reach the next committed turn", noProgressMs: 15_000, overallMs: 45_000,
    });
    const next = await game(host, gameId);
    expect(next.turn_clock).toMatchObject({
      active_player: "B", turn_sequence: next.turn_sequence, duration_seconds: 1,
    });
    expect(next.turn_clock.remaining_ms).toBeLessThanOrEqual(1000);

    const runtime = process.env.MTG_E2E_RUNTIME_RESOLVED;
    const cardDb = process.env.MTG_E2E_CARD_DB_RESOLVED;
    const python = process.env.MTG_E2E_PYTHON_RESOLVED;
    if (!runtime || !cardDb || !python) throw new Error("Missing isolated Game Record paths");
    const repository = path.resolve("..");
    const record = path.join(runtime, "games", gameId);
    const { stdout } = await execFileAsync(
      python, [path.join(repository, "simctl.py"), "replay", record, "--db", cardDb],
      { cwd: repository, windowsHide: true, maxBuffer: 4 * 1024 * 1024 },
    );
    const replay = JSON.parse(stdout.trim());
    expect(replay.ok).toBe(true);
    expect(replay.mode).toBe("command_replay");
    expect(replay.final_state_hash).toBe(replay.expected_state_hash);
    await info.attach("turn-clock-replay", {
      body: JSON.stringify({ mode: replay.mode, state_hash: replay.final_state_hash }),
      contentType: "application/json",
    });
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});
