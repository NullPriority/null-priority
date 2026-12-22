import { execFile } from "node:child_process";
import { readFile } from "node:fs/promises";
import path from "node:path";
import { promisify } from "node:util";
import { expect, test, type Page } from "@playwright/test";
import { clickMove, projectedPacket } from "./support/playtest";
import { startRoomGame } from "./support/startup";

const execFileAsync = promisify(execFile);

async function signIn(page: Page, displayName: string) {
  await page.goto("/");
  await page.getByTestId("display-name").fill(displayName);
  await page.getByTestId("create-guest").click();
  await expect(page.getByRole("heading", { name: "Find your table" })).toBeVisible();
  await page.evaluate(async () => {
    const module = "/src/api.ts";
    const { api } = await import(module);
    const { guest_id: guest } = await api.tableSettings();
    await api.updateTableSettings(guest, { preferences: { autoPass: false } });
  });
}

async function submitDeck(page: Page, commander: string, land: string, name: string) {
  await page.getByTestId("deck-paste-toggle").click();
  await page.getByTestId("deck-name").fill(name);
  await page.getByTestId("commander-name").fill(commander);
  await page.getByTestId("deck-list").fill("Commander:\n1 " + commander + "\n\nMainboard:\n99 " + land);
  await page.getByTestId("submit-deck").click();
  await page.getByRole("button", { name: "Save as private", exact: true }).click();
  await expect(page.getByRole("button", { name: "Change deck", exact: true })).toBeVisible();
}

test("@browser-lifecycle Room rules publish a Commander bracket and house rules and preserves exact duel replay", async ({ browser }, info) => {
  test.setTimeout(150_000);
  const contexts = await Promise.all([browser.newContext(), browser.newContext()]);
  try {
    for (const context of contexts) await context.route("**/api/v1/cards/*/image?*", (route) => route.abort());
    const [host, pilot] = await Promise.all(contexts.map((context) => context.newPage()));
    await Promise.all([signIn(host, "Rule Zero host"), signIn(pilot, "Rule Zero pilot")]);
    await host.getByTestId("room-size").selectOption("2");
    await host.getByTestId("create-room").click();
    const invite = await host.getByTestId("room-invite").textContent();
    expect(invite).toBeTruthy();
    await pilot.getByTestId("invite-code").fill(invite!);
    await pilot.getByTestId("seat-select").selectOption("B");
    await pilot.getByTestId("join-room").click();
    await expect(pilot.getByTestId("seat-B")).toContainText("Rule Zero pilot");

    const hostChecklist = host.getByRole("region", { name: "Room rules", exact: true });
    const pilotChecklist = pilot.getByRole("region", { name: "Room rules", exact: true });
    await expect(pilotChecklist).toHaveCount(0);
    await hostChecklist.getByRole("button", { name: "Edit room rules" }).click();
    await hostChecklist.getByLabel("Commander bracket").selectOption("4");
    await expect(hostChecklist.getByLabel("Proxies")).toHaveCount(0);
    await expect(hostChecklist.getByLabel("Expected length (minutes)")).toHaveCount(0);
    await hostChecklist.getByLabel("House rules").fill("No mass land destruction.");
    const saved = host.waitForResponse((response) => response.request().method() === "PUT"
      && new URL(response.url()).pathname.endsWith("/rule-zero"));
    await hostChecklist.getByRole("button", { name: "Save room rules", exact: true }).click();
    const receipt = await saved;
    expect(receipt.ok(), await receipt.text()).toBe(true);
    expect(receipt.headers()["cache-control"]).toBe("private, no-store");
    await expect(pilotChecklist.getByText("No mass land destruction.", { exact: true })).toBeVisible();
    await expect(pilotChecklist.getByText("4", { exact: true })).toBeVisible();
    await expect(pilotChecklist.getByRole("button")).toHaveCount(0);
    await hostChecklist.getByRole("button", { name: "Edit room rules" }).click();
    await expect(hostChecklist.getByLabel("Commander bracket")).toHaveValue("4");
    await hostChecklist.getByRole("button", { name: "Cancel" }).click();

    await Promise.all([
      submitDeck(host, "Yargle and Multani", "Swamp", "Rule Zero host deck"),
      submitDeck(pilot, "Adeline, Resplendent Cathar", "Plains", "Rule Zero pilot deck"),
    ]);
    const starting = host.waitForRequest((request) => request.method() === "POST"
      && /^\/api\/v1\/rooms\/[^/]+\/start$/.test(new URL(request.url()).pathname));
    await startRoomGame(host, "B");
    expect((await starting).postDataJSON()).toEqual({ first_player: "B", use_reviewed_card_data: false });
    for (const page of [pilot, host]) await clickMove(page, page.getByTestId("action-keep"));
    const packet = await projectedPacket(host);
    expect(packet.state.players.A.life).toBe(40);
    expect(packet.state.players.B.life).toBe(40);
    expect(packet.state.turn.active).toBe("B");
    expect(JSON.stringify(packet)).not.toContain("No mass land destruction.");

    const gameId = await host.locator(".game-shell").getAttribute("data-game-id");
    const runtime = process.env.MTG_E2E_RUNTIME_RESOLVED;
    const cardDb = process.env.MTG_E2E_CARD_DB_RESOLVED;
    const python = process.env.MTG_E2E_PYTHON_RESOLVED;
    if (!gameId || !runtime || !cardDb || !python) throw new Error("Missing isolated Game Record paths");
    await expect.poll(() => host.evaluate(async (id) => {
      const module = "/src/api.ts";
      const { request } = await import(module);
      const progress = await request("/api/v1/games/" + id + "/progress");
      return progress.persistence?.pending ?? null;
    }, gameId)).toBe(false);
    const record = path.join(runtime, "games", gameId);
    const manifest = JSON.parse(await readFile(path.join(record, "manifest.json"), "utf8"));
    expect(manifest.format).toMatchObject({
      profile: "commander_duel", starting_life: 40, free_mulligans: 0, first_player_draws: false,
    });
    expect(JSON.stringify(manifest)).not.toContain("No mass land destruction.");
    const repository = path.resolve("..");
    const { stdout } = await execFileAsync(
      python, [path.join(repository, "simctl.py"), "replay", record, "--db", cardDb],
      { cwd: repository, windowsHide: true, maxBuffer: 4 * 1024 * 1024 },
    );
    const replay = JSON.parse(stdout.trim());
    expect(replay.ok).toBe(true);
    expect(replay.mode).toBe("command_replay");
    expect(replay.final_state_hash).toBe(replay.expected_state_hash);
    await info.attach("rule-zero-replay", {
      body: JSON.stringify({ mode: replay.mode, state_hash: replay.final_state_hash }),
      contentType: "application/json",
    });
  } finally {
    await Promise.all(contexts.map((context) => context.close()));
  }
});
