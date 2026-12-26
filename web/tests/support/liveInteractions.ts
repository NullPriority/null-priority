import path from "node:path";
import { activeFields, record } from "../../src/choices.ts";
import { expect, test, type Browser, type Page } from "@playwright/test";
import type { PublicGameEvent } from "../../src/api.ts";
import { projectedPacket } from "./playtest.ts";
import { openGameMenu } from "./startup.ts";
import type { CommandEnvelope, Decision } from "../../src/generated/protocol.ts";

type Scene = "overflow" | "overflow-2000" | "dice" | "coin" | "vote" | "secret" | "delegated-secret" | "surveil" | "vault" | "monarch" | "initiative" | "dungeon" | "distribution" | "copy"
  | "delayed-secret" | "modes" | "balor" | "replacement" | "search-election" | "entry-name" | "siege" | "grave-pair" | "library-order" | "nomination" | "grave-order" | "pile"
  | "cleanup" | "trigger" | "assist" | "battle" | "transform" | "ignored"
  | "permission" | "companion" | "method" | "mulligan" | "cost" | "vocabulary" | "resolution" | "commander" | "faces" | "attachment" | "stonehewer" | "state" | "special" | "prevention" | "fights" | "repeat" | "roles" | "foreign-roles"
  | "combat" | "payment" | "artifact-tap" | "artifact-return" | "map" | "integer" | "boolean"
  | "contract" | "search-decline" | "search-empty" | "search-one" | "myriad" | "public-piles" | "manifest-zero" | "manifest-creature" | "manifest-noncreature" | "manifest-two";
const seats = ["A", "B", "C", "D"] as const;
export type LiveGame = { pages: Record<typeof seats[number], Page>; spectator: Page; gameId: string };

async function signIn(page: Page, name: string) {
  await page.goto("/");
  await page.getByTestId("display-name").fill("Witness " + name);
  await page.getByTestId("create-guest").click();
  await expect(page.getByRole("heading", { name: "Find your table" })).toBeVisible();
  return page.evaluate(async () => {
    const modulePath = "/src/api.ts";
    const { api } = await import(modulePath);
    const { guest } = await api.me();
    // Exercise explicit priority actions without racing the ordinary auto-pass.
    await api.updateTableSettings(guest.guest_id, { preferences: { autoPass: false } });
    const key = "np:tabletop:v1:" + guest.guest_id;
    const prefs = JSON.parse(localStorage.getItem(key) ?? "{}");
    localStorage.setItem(key, JSON.stringify({ ...prefs, scene: false, environment: "quiet" }));
    return guest.guest_id as string;
  });
}

// Only scene setup uses a test endpoint. The game page then obtains its own
// authorized projection, sends ordinary commands and consumes the real log.
export async function withGame(browser: Browser, scene: Scene, run: (game: LiveGame) => Promise<void>) {
  const names = [...seats, "Viewer"];
  const contexts = await Promise.all(names.map(() => browser.newContext({
    viewport: { width: 1366, height: 768 }, reducedMotion: "reduce",
  })));
  try {
    const clients = await Promise.all(contexts.map(ctx => ctx.newPage()));
    const guest_ids = await Promise.all(clients.map((p, i) => signIn(p, names[i])));
    const [A, B, C, D, spectator] = clients;
    const game = await A.evaluate(async ({ scene, guest_ids }) => {
      const cookies = document.cookie.split(";").map(row => row.trim());
      const token = cookies.find(value => value.startsWith("commander_csrf_" + location.port + "="))
        ?? cookies.find(value => value.startsWith("commander_csrf="));
      const response = await fetch("/api/v1/test/interaction/" + scene, {
        method: "POST", headers: { "Content-Type": "application/json",
          "X-Commander-Tab": sessionStorage.getItem("commander-browser-tab")!,
          "X-CSRF-Token": decodeURIComponent(token?.split("=")[1] ?? "") },
        body: JSON.stringify({ guest_ids }),
      });
      if (!response.ok) throw new Error("Fixture setup HTTP " + response.status + " " + await response.text());
      return await response.json() as { room_id: string; game_id: string };
    }, { scene, guest_ids });
    const openTable = async (page: Page, i: number) => {
      if (scene === "nomination" && i === 3) return;
      await page.evaluate(id => sessionStorage.setItem("commander-room", id), game.room_id);
      await page.goto("/tabletop");
      await expect(page.locator(".game-shell")).toHaveAttribute("data-game-id", game.game_id, { timeout: 40_000 });
    };
    if (scene === "artifact-return") {
      // The shell precedes the lazy MatchStage import. Avoid five concurrent cold module loads.
      for (const [i, page] of clients.entries()) {
        await openTable(page, i);
        await expect(page.getByTestId("meridian-field")).toBeVisible();
      }
    } else {
      await Promise.all(clients.map(openTable));
    }
    await run({ pages: { A, B, C, D }, spectator, gameId: game.game_id });
  } finally {
    await Promise.all(contexts.map(ctx => ctx.close()));
  }
}

export async function publicEvents(page: Page, gameId: string): Promise<PublicGameEvent[]> {
  return page.evaluate(async id => {
    const events = [];
    let after = 0;
    for (;;) {
      const response = await fetch("/api/v1/games/" + id + "/events?limit=20&after=" + after, {
        headers: { "X-Commander-Tab": sessionStorage.getItem("commander-browser-tab")! },
      });
      if (!response.ok) throw new Error("History HTTP " + response.status);
      const data = await response.json();
      events.push(...data.events);
      if (!data.has_more) return events;
      if (data.next_after <= after) throw new Error("History cursor stalled");
      after = data.next_after;
    }
  }, gameId);
}

export async function captureResult(page: Page, name: string) {
  const directory = process.env.NP_LAB_CAPTURE;
  if (directory && page.context().browser()?.browserType().name() === "chromium") {
    await page.getByRole("complementary", { name: "Game outcomes" }).screenshot({
      path: path.join(directory, "live-" + name + ".png"), animations: "disabled",
    });
  }
}

export async function openResults(page: Page) {
  const panel = page.getByRole("complementary", { name: "Game outcomes" });
  const toggle = panel.locator(":scope > button").first();
  // Delayed releases may be older than the snapshot's event tail.
  await expect(page.locator(".game-shell")).toBeVisible();
  if (!await toggle.isVisible()) {
    await openGameMenu(page);
    await page.getByRole("button", { name: "Recent results", exact: true }).click();
  }
  await expect(toggle).toBeVisible();
  if (await toggle.getAttribute("aria-expanded") === "false") await toggle.click();
  const tray = panel.getByRole("region", { name: "Results" });
  await expect(tray).toBeVisible();
  return tray;
}

// This annotation contains no credentials, game or decision IDs, card names,
// answer values, timestamps or event data. It records exactly the offer used.
export function recordOffer(decision: Decision, envelope: CommandEnvelope, duplicate: boolean) {
  const action = decision?.legal_actions.find(row => row.id === envelope.action_id);
  expect(Boolean(action && decision.id === envelope.decision_id && decision.cap === envelope.capability),
    "The submission used the observed, issued action and capability").toBe(true);
  const operation = decision.ctx.operation;
  const controls = [...new Set((action?.form?.fields ?? []).map(field => field.control)
    .filter((control): control is string => typeof control === "string"))].sort();
  // A field may be optional, inactive, supplied by a selected cost variant
  // or defaulted. Record key presence independently of the top-level offer.
  const answers = record(envelope.choices);
  const submitted = action?.form ? [...new Set(activeFields(action.form, answers)
    .filter(field => typeof field.name === "string" && Object.hasOwn(answers, field.name))
    .map(field => field.control).filter((type): type is string => typeof type === "string"))].sort() : [];
  test.info().annotations.push({ type: "issued-action-v2", description: JSON.stringify({
    submitted,
    kind: decision.kind,
    operation: typeof operation === "string" && /^[a-z][a-z0-9_]*$/.test(operation) ? operation : null,
    controls, duplicate,
  }) });
}

export async function submitOnce(page: Page, submit: () => Promise<void>, duplicate = false): Promise<CommandEnvelope> {
  const { decision } = await projectedPacket(page);
  const url = /\/api\/v1\/games\/[^/]+\/commands$/;
  if (duplicate) {
    await page.route(url, async route => {
      const original = await route.fetch();
      const retry = await route.fetch();
      const { receipt } = await original.json();
      expect((await retry.json()).receipt).toMatchObject({
        ok: true, replayed: true, command_id: receipt.command_id,
        event_ids: receipt.event_ids, state_revision: receipt.state_revision,
      });
      await route.fulfill({ response: original });
    }, { times: 1 });
  }
  const [response] = await Promise.all([page.waitForResponse(url), submit()]);
  const envelope: CommandEnvelope = response.request().postDataJSON();
  const { receipt } = await response.json();
  expect(receipt).toMatchObject({ ok: true, replayed: false, command_id: envelope.command_id });
  recordOffer(decision, envelope, duplicate);
  return envelope;
}

export async function passActionAndWait(pilot: Page) {
  const pass = pilot.getByTestId("action-pass");
  await expect(pass).toBeEnabled();
  await submitOnce(pilot, () => pass.press("Enter"));
  await expect(pass).toBeHidden();
}

export async function passRoundAndReloadA(pages: LiveGame["pages"], gameId: string) {
  for (const pilot of [pages.A, pages.B, pages.C, pages.D]) {
    await passActionAndWait(pilot);
  }
  await pages.A.reload();
  await expect(pages.A.locator(".game-shell")).toHaveAttribute("data-game-id", gameId);
}
