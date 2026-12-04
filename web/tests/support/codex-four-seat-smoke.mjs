import assert from "node:assert/strict";
import { readFile, writeFile } from "node:fs/promises";

const env = process.env;
delete env.DEBUG;
delete env.PWDEBUG;
delete env.NODE_DEBUG;
const setupTimeout = 120_000;
const seats = ["A", "B", "C", "D"];
const evidence = {
  status: "not_started", stage: "configuration", filled_seats: [], starting_life: 1,
  spectator: null, browser_command_attempts: 0, game_id: null, winner: null, draw: false,
  accepted_commands: null,
};
let browser;
let page;
let latestPublicGame;

function trustedBase() {
  const url = new URL(env.QUORUNE_CODEX_SMOKE_URL);
  assert.ok(["localhost", "127.0.0.1", "[::1]"].includes(url.hostname));
  assert.ok(["http:", "https:"].includes(url.protocol) && !url.username && !url.password);
  assert.ok(url.pathname === "/" && !url.search && !url.hash && url.port);
  return url.href;
}

async function openSetup(setup) {
  if (await setup.getAttribute("open") === null) await setup.locator("summary").click();
}

async function fillDeck(setup, seat, deck) {
  await setup.getByLabel("Deck name").fill(`Codex smoke seat ${seat}`);
  await setup.getByLabel("Pasted deck list").fill(deck);
  const model = setup.getByRole("combobox", { name: "Model", exact: true });
  if (env.QUORUNE_CODEX_SMOKE_MODEL_LABEL) await model.selectOption({ label: env.QUORUNE_CODEX_SMOKE_MODEL_LABEL });
  const effort = setup.getByRole("combobox", { name: "Reasoning effort", exact: true });
  if (env.QUORUNE_CODEX_SMOKE_EFFORT) await effort.selectOption(env.QUORUNE_CODEX_SMOKE_EFFORT);
  const ultrafast = setup.getByLabel("Ultrafast", { exact: false });
  if (await ultrafast.isEnabled()) await ultrafast.setChecked(env.QUORUNE_CODEX_SMOKE_ULTRAFAST === "1");
  await setup.getByLabel("Playing instructions (optional)").fill(
    "Play to win under ordinary Commander rules. Keep a usable opening hand, play a land each turn where possible, "
    + "and prioritize legal, lethal damage to opponents or unblocked attacks. Yield when there is no useful response.",
  );
}

function observePublicGame(page) {
  page.on("websocket", (socket) => {
    if (!/^\/api\/v1\/games\/[\da-f]{32}\/stream$/.test(new URL(socket.url()).pathname)) return;
    socket.on("framereceived", ({ payload }) => {
      if (typeof payload !== "string") return;
      try {
        const { game } = JSON.parse(payload);
        if (game?.game_id === evidence.game_id && game.role === "spectator") {
          latestPublicGame = {
            spectator: game.spectator === true && game.seat === null,
            commands: Number.isSafeInteger(game.commands) ? game.commands : null,
          };
        }
      } catch {
        // Stream diagnostics never retain frame contents.
      }
    });
  });
}

async function main() {
  const base = trustedBase();
  const origin = new URL(base).origin;
  const terminalTimeout = Number(env.QUORUNE_CODEX_SMOKE_TIMEOUT_MS ?? 1_200_000);
  assert.ok(Number.isSafeInteger(terminalTimeout) && terminalTimeout > 0);
  const deck = (await readFile(env.QUORUNE_CODEX_SMOKE_DECK_FILE ?? new URL("./codex-smoke-deck.txt", import.meta.url), "utf8")).trim();
  assert.ok(deck.length > 0);
  const { chromium } = await import("@playwright/test");
  browser = await chromium.launch({ headless: true, timeout: setupTimeout });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: false });
  await context.route("**/*", (route) => {
    const request = route.request();
    return request.isNavigationRequest() && new URL(request.url()).origin !== origin ? route.abort() : route.continue();
  });
  await context.route("**/api/v1/games/*/commands", async (route) => {
    if (route.request().method() === "POST") {
      evidence.browser_command_attempts++;
      await route.abort();
    } else {
      await route.continue();
    }
  });
  page = await context.newPage();
  page.setDefaultTimeout(setupTimeout);
  observePublicGame(page);
  evidence.stage = "create-private-room";
  await page.goto(base);
  await page.getByTestId("display-name").fill("Codex four-seat smoke");
  await page.getByTestId("create-guest").click();
  await page.getByTestId("room-size").selectOption("4");
  await page.getByLabel("Table visibility").selectOption("invite");
  await page.getByTestId("create-room").click();
  const setup = page.locator("details.codex-seat-setup");
  await openSetup(setup);

  evidence.stage = "pair-browser";
  const pairing = setup.getByLabel("Codex pairing code");
  await pairing.waitFor({ state: "visible" });
  assert.equal(new URL(page.url()).origin, origin);
  let code = (await readFile(env.QUORUNE_CODEX_SMOKE_PAIRING_FILE, "utf8")).trim();
  assert.ok(code.length >= 32 && code.length <= 128);
  await pairing.fill(code);
  code = "";
  await setup.getByRole("button", { name: "Pair Codex", exact: true }).click();
  await setup.getByRole("combobox", { name: "Model", exact: true }).waitFor({ state: "visible" });

  for (const seat of ["B", "C", "D", "A"]) {
    evidence.stage = `configure-seat-${seat}`;
    await openSetup(setup);
    if (seat === "A") await setup.getByRole("button", { name: "Use Codex for my seat", exact: true }).click();
    else await setup.getByLabel("Open seat").selectOption(seat);
    await fillDeck(setup, seat, deck);
    await setup.getByRole("button", { name: seat === "A" ? "Replace my seat with Codex" : "Add Codex player", exact: true }).click();
    await page.getByTestId(`seat-${seat}`).getByText("Codex player", { exact: true }).waitFor({ state: "visible" });
    evidence.filled_seats.push(seat);
  }
  await page.getByTestId("watch-mode").waitFor({ state: "visible" });
  evidence.spectator = true;
  for (const seat of seats) assert.ok(await page.getByTestId(`seat-${seat}`).getByText("Codex player", { exact: true }).isVisible());
  evidence.stage = "start-all-codex";
  await page.getByText("Advanced settings", { exact: true }).click();
  await page.getByLabel("Starting life per player").fill(String(evidence.starting_life));
  const started = page.waitForResponse((response) => {
    const path = new URL(response.url()).pathname;
    return /^\/api\/v1\/rooms\/[\da-f]{32}\/start$/.test(path) && response.request().method() === "POST";
  });
  await page.getByTestId("start-game").click();
  const response = await started;
  assert.ok(response.ok());
  const { game_id } = await response.json();
  assert.ok(typeof game_id === "string" && /^[\da-f]{32}$/.test(game_id));
  evidence.game_id = game_id;

  evidence.stage = "observe-terminal";
  const complete = page.getByTestId("game-over-banner");
  const paused = page.getByTestId("paused-banner");
  // Each explicit pause needs operator inspection. The browser observer never resumes it.
  await complete.or(paused).first().waitFor({ state: "visible", timeout: terminalTimeout });
  if (await paused.isVisible()) {
    evidence.status = "paused";
    evidence.stage = "match-paused";
    process.exitCode = 2;
    return;
  }
  const outcome = await complete.locator("span").first().textContent();
  const winner = /Seat ([ABCD]) wins\./.exec(outcome ?? "");
  evidence.winner = winner?.[1] ?? null;
  evidence.draw = outcome === "The game ended in a draw.";
  evidence.accepted_commands = latestPublicGame?.commands ?? null;
  if (latestPublicGame) evidence.spectator = latestPublicGame.spectator;
  assert.ok(evidence.winner || evidence.draw);
  assert.equal(evidence.spectator, true);
  assert.equal(evidence.browser_command_attempts, 0);
  evidence.status = "complete";
  evidence.stage = "finished";
}

try {
  await main();
} catch {
  evidence.status = "failed";
  process.exitCode = 1;
} finally {
  await browser?.close().catch(() => {});
  const output = JSON.stringify(evidence, null, 2) + "\n";
  try {
    if (env.QUORUNE_CODEX_SMOKE_RECEIPT) await writeFile(env.QUORUNE_CODEX_SMOKE_RECEIPT, output);
    else process.stdout.write(output);
  } catch {
    process.exitCode = 1;
    process.stderr.write("Could not write the smoke receipt.\n");
  }
}
