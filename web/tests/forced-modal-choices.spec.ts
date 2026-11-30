import { createHash } from "node:crypto";
import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import type { GameLifecycle, Room } from "../src/api";
import type { CommandEnvelope, Decision, JsonValue } from "../src/generated/protocol";

const roomId = "a".repeat(32);
const gameId = "b".repeat(32);
const guestId = "c".repeat(32);
const singletonCard = { name: "objects", label: "Objects", control: "refs", required: true,
  minimum: 1, maximum: 1, options: [{ label: "Only card", value: "A17" }] };

function modal(id: string, fields: Record<string, JsonValue>[], operation: string, actor = "A"): Decision {
  return {
    id, kind: "semantic.choice", actor, sim: 0, allow: ["choose"], cap: `cap:${id}`, ctx: { operation },
    legal_actions: [{ id: "choose", action: "choose", form: { v: 1, fields, submit_label: "Confirm" } }],
  };
}

async function table(page: Page) {
  let stream: WebSocketRoute | undefined;
  let revision = 0;
  let status: GameLifecycle["status"] = "active";
  const commands: CommandEnvelope[] = [];
  const room: Room = { room_id: roomId, owner_guest_id: guestId, game_id: gameId, status: "active", spectator: false,
    format_profile: "commander_duel", seat_count: 2, seats: [] };
  const lifecycle = (): GameLifecycle => ({
    game_id: gameId, room_id: roomId, format_profile: "commander_duel", status, state_revision: revision,
    seat: "A", spectator: false, role: "player", owner: true, can_stop: true, can_resume: false,
    created_at: "2026-11-28T12:00:00Z", updated_at: "2026-11-28T12:00:00Z", turn_sequence: 1,
    active_player: "A", phase: "precombat_main", step: "main", pending_principals: ["pilot:A"],
    winner: null, game_over: false, draw: false, pause_reason: null, commands: commands.length, decisions: 0, events: 0,
    persistence: { pending: false, pending_seconds: null, last_total_seconds: null,
      last_authoritative_seconds: null, last_derived_review_seconds: null },
  });
  await page.addInitScript((id) => sessionStorage.setItem("commander-room", id), roomId);
  await page.route("**/api/v1/**", async (route) => {
    switch (new URL(route.request().url()).pathname) {
      case "/api/v1/system": return route.fulfill({ json: { card_data: { ready: true } } });
      case "/api/v1/me": return route.fulfill({ json: { guest: { guest_id: guestId, display_name: "Fixture player", expires_at: "2099-01-01" } } });
      case "/api/v1/me/table-preferences": return route.fulfill({ json: { guest_id: guestId, preferences: {}, colors: null } });
      case "/api/v1/rooms/" + roomId: return route.fulfill({ json: { room } });
      case "/api/v1/games/" + gameId: return route.fulfill({ json: { game: lifecycle() } });
      case "/api/v1/games/" + gameId + "/commands": {
        const command = route.request().postDataJSON() as CommandEnvelope;
        commands.push(command);
        return route.fulfill({ json: { receipt: {
          ok: true, code: "accepted", summary: "Fixture accepts the command.", game_id: gameId,
          command_id: command.command_id, decision_id: command.decision_id, state_revision: revision,
          state_changed: false, event_ids: [], replayed: false,
        } } });
      }
      default: return route.fulfill({ status: 404, body: "Fixture route unavailable." });
    }
  });
  await page.routeWebSocket(`**/api/v1/games/${gameId}/stream`, (socket) => { stream = socket; });
  await page.goto("/");
  await expect.poll(() => Boolean(stream)).toBe(true);
  return {
    commands,
    async publish(decision: Decision | null, nextStatus: GameLifecycle["status"] = "active",
      stack: Record<string, JsonValue>[] = [], battlefield: Record<string, JsonValue>[] = []) {
      status = nextStatus;
      revision++;
      const state = { game: { id: gameId }, players: { A: { life: 40, in: 1, bf: battlefield }, B: { life: 40, in: 1 } },
        stack, turn: { active: "A", phase: "precombat_main", priority: "A", seq: 1, step: "main" } };
      const canonical = JSON.stringify(state, (_key, value: unknown) => {
        if (value === null || typeof value !== "object" || Array.isArray(value)) return value;
        const row = value as Record<string, unknown>;
        return Object.fromEntries(Object.keys(row).sort().map((key) => [key, row[key]]));
      });
      stream!.send(JSON.stringify({ type: "projection", game: lifecycle(), packet: {
        v: "3.0", mode: "full", principal: "pilot:A", base: null, view_revision: revision, pkt: revision,
        view: createHash("sha256").update(canonical).digest("hex").slice(0, 20), decision, state,
      } }));
      await expect(page.locator(".game-shell").first()).toHaveAttribute("data-view-revision", String(revision));
    },
  };
}

test("submits a uniquely forced modal once, including after remount, through the ordinary command", async ({ page }) => {
  const fixture = await table(page);
  const choice = modal("forced", [singletonCard, { name: "amount", control: "integer", required: true, minimum: 3, maximum: 3 }],
    "move_permanent");
  await fixture.publish(choice);
  await expect.poll(() => fixture.commands.length).toBe(1);
  expect(fixture.commands[0]).toMatchObject({
    action_id: "choose", decision_id: "forced", capability: "cap:forced", choices: { objects: ["A17"], amount: 3 },
  });
  await fixture.publish(choice);
  await fixture.publish(null);
  await fixture.publish(choice);

  await fixture.publish(modal("new-forced", [{ name: "destination", control: "select", required: true,
    options: [{ label: "Graveyard", value: "graveyard" }] }], "move_permanent"));
  await expect.poll(() => fixture.commands.length).toBe(2);
  expect(fixture.commands.map((command) => command.decision_id)).toEqual(["forced", "new-forced"]);
});

test("waits for an active table and submits the sole offered mode and target", async ({ page }) => {
  const fixture = await table(page);
  const group = { id: "creature", zones: ["battlefield"], categories: ["permanent"],
    min: 1, max: 1, distinct: true, allow_reuse: false, different_from_groups: [], legal_refs: ["B1"] };
  const fields = [{ name: "targets", control: "targets", required: true, schema: {
    mode_count: 1, min_modes: 1, max_modes: 1, legal_modes: ["1"], legal_refs: ["B1"], mode_schemas: { "1": { groups: [group] } },
  } }];
  const decision = { ...modal("mandatory-mode", fields, ""), kind: "semantic.target" };
  await fixture.publish(decision, "paused");
  await expect(page.getByTestId("paused-decision")).toBeVisible();
  await expect(page.getByTestId("submit-choice")).toHaveCount(0);
  expect(fixture.commands).toEqual([]);
  await fixture.publish(decision);
  await expect.poll(() => fixture.commands.length).toBe(1);
  expect(fixture.commands[0]).toMatchObject({ capability: "cap:mandatory-mode", choices: {
    modes: ["1"], targets: { creature: ["B1"] },
  } });
});

test("defaults a single required choice but leaves unfinished, optional, and foreign forms unsubmitted", async ({ page }) => {
  const fixture = await table(page);
  const mixed = modal("mixed", [singletonCard, { name: "name", label: "Name", control: "text", required: true }], "choose_name");
  await fixture.publish(mixed);
  const form = page.getByTestId("contextual-decision");
  await expect(form.getByRole("checkbox", { name: "Only card" })).toBeChecked();
  expect(fixture.commands).toEqual([]);
  await form.getByTestId("choice-name").fill("Forest");
  await form.getByTestId("submit-choice").click();
  await expect.poll(() => fixture.commands.length).toBe(1);
  expect(fixture.commands[0].choices).toEqual({ objects: ["A17"], name: "Forest" });

  await fixture.publish(modal("optional-pay", [{ name: "pay", control: "boolean", required: true, legal_values: [true] }],
    "offer_optional_mana_payment"));
  await expect(form.getByRole("radio", { name: "Pay" })).toBeVisible();
  await fixture.publish(modal("zero", [{ ...singletonCard, minimum: 0, required: false }], "select_objects"));
  await expect(form.getByRole("checkbox", { name: "Only card" })).not.toBeChecked();
  await fixture.publish(modal("other-seat", [singletonCard], "move_permanent", "B"));
  await fixture.publish(modal("next-forced", [singletonCard], "move_permanent"));
  await expect.poll(() => fixture.commands.length).toBe(2);
  expect(fixture.commands.map((command) => command.decision_id)).toEqual(["mixed", "next-forced"]);
});

test("auto-pass resumes after a remembered draw interrupts Pass turn", async ({ page }) => {
  const fixture = await table(page);
  const tutor = { id: "S1", kind: "spell", ctl: "B", label: "Enlightened Tutor" };
  const trigger = { id: "S2", kind: "triggered_ability", ctl: "A", cid: "rhystic", label: "Rhystic Study" };
  const priority = (id: string, otherActions: Decision["legal_actions"] = []): Decision => ({
    id, kind: "priority", actor: "A", sim: 0, allow: ["pass"], cap: `cap:${id}`, ctx: {},
    legal_actions: [{ id: "pass", action: "pass", label: "Pass" }, ...otherActions],
  });
  const offer = {
    ...modal("rhystic-draw", [{ name: "choice", control: "select", required: true, options: [
      { label: "Draw", value: "draw" }, { label: "Decline", value: "decline" },
    ] }], "offer_draw"),
    ctx: { operation: "offer_draw", stack: trigger.id },
  };
  await page.evaluate(({ game, source }) => {
    const scope = ["pilot:A", "A", source.cid, source.ctl, source.label, "offer_draw", null];
    sessionStorage.setItem(`quorune:trigger-response:${game}:${JSON.stringify(scope)}`, JSON.stringify("draw"));
  }, { game: gameId, source: trigger });

  await fixture.publish(priority("before-trigger", [{ id: "cast", action: "cast", label: "Respond" }]), "active", [trigger, tutor]);
  await page.getByRole("button", { name: "Pass turn", exact: true }).click();
  await expect.poll(() => fixture.commands.length).toBe(1);
  await fixture.publish(offer, "active", [trigger, tutor]);
  await expect.poll(() => fixture.commands.length).toBe(2);
  expect(fixture.commands[1]).toMatchObject({ decision_id: "rhystic-draw", choices: { choice: "draw" } });
  await fixture.publish(priority("after-trigger"), "active", [tutor]);
  await expect.poll(() => fixture.commands.length).toBe(3);
  expect(fixture.commands[2]).toMatchObject({ decision_id: "after-trigger", action_id: "pass", choices: {} });
  await expect(page.getByText("Priority held · Required choice", { exact: true })).toHaveCount(0);
});

test("shares the dock toolbar and resizes the right column and activity independently", async ({ page }) => {
  await page.setViewportSize({ width: 1500, height: 900 });
  const fixture = await table(page);
  await fixture.publish(null);
  const toolbar = page.getByTestId("table-bottom-dock").locator(".table-dock-toolbar");
  await expect(toolbar.getByText("Loop shortcut", { exact: true })).toBeVisible();
  await expect(toolbar.getByText("Priority stops", { exact: true })).toBeVisible();
  await expect(toolbar.getByRole("button", { name: "Pass turn", exact: true })).toBeVisible();
  const zones = toolbar.getByRole("group", { name: "Seat A card zones" });
  await expect(zones.getByRole("button", { name: "Library 0", exact: true })).toBeVisible();
  expect((await zones.boundingBox())!.width).toBeLessThan(330);
  const panel = page.getByTestId("activity-panel");
  await expect(panel.getByRole("button", { name: "Compact", exact: true })).toHaveCount(0);
  await expect(panel.getByRole("button", { name: "Full log", exact: true })).toHaveCount(0);

  const sidebar = page.getByRole("complementary", { name: "Stack, card viewer and game activity" });
  const width = (await sidebar.boundingBox())!.width;
  await page.getByRole("separator", { name: "Resize the right column" }).press("ArrowLeft");
  await expect.poll(async () => (await sidebar.boundingBox())!.width).toBeGreaterThan(width);
  const height = (await panel.boundingBox())!.height;
  await panel.getByRole("separator", { name: "Resize recent activity" }).press("ArrowDown");
  await expect.poll(async () => (await panel.boundingBox())!.height).toBeGreaterThan(height);
  await panel.getByRole("button", { name: "Full screen", exact: true }).click();
  const log = page.getByRole("dialog", { name: "Complete game log" });
  await expect(log.getByRole("list", { name: "Game events" })).toBeVisible();
  await expect(log.getByRole("button", { name: "Full log", exact: true })).toHaveCount(0);
  await log.getByRole("button", { name: "Back to table" }).click();

  await page.setViewportSize({ width: 390, height: 700 });
  await expect(toolbar.getByRole("button", { name: "Pass turn", exact: true })).toBeInViewport();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
});

test("land cards use available room before shrinking a crowded row", async ({ page }) => {
  await page.setViewportSize({ width: 850, height: 750 });
  const fixture = await table(page);
  const lands = (count: number) => Array.from({ length: count }, (_, index) => ({
    id: `A${index + 1}`, n: `Test land ${index + 1}`, t: "Land",
  }));
  await fixture.publish(null, "active", [], lands(2));
  const row = page.getByTestId("player-A").getByRole("group", { name: "Lands", exact: true });
  const cards = row.locator(".battlefield-card");
  await expect(cards).toHaveCount(2);
  const roomy = (await cards.first().boundingBox())!.width;
  expect(roomy).toBeGreaterThan(44);
  await fixture.publish(null, "active", [], lands(22));
  await expect(cards).toHaveCount(22);
  await expect.poll(async () => (await cards.first().boundingBox())!.width).toBeLessThan(roomy);
  const first = (await cards.first().boundingBox())!;
  const last = (await cards.last().boundingBox())!;
  expect(Math.abs(first.y - last.y)).toBeLessThanOrEqual(1);
});

test("many priority actions keep the main control and organize spells and abilities", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  const fixture = await table(page);
  const spells = Array.from({ length: 10 }, (_, index) => ({
    id: `cast:${index}`, action: "cast", label: `Cast playable card ${index + 1}`,
  }));
  await fixture.publish({
    id: "busy-priority", kind: "priority", actor: "A", sim: 0,
    allow: ["pass", "cast", "activate"], cap: "cap:busy-priority", ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }, ...spells, { id: "activate", action: "activate", label: "Activate Zimone and Dina" }],
  });
  const menu = page.getByTestId("decision-panel");
  await expect(menu.getByRole("group", { name: "Priority controls" }).getByTestId("action-pass")).toBeVisible();
  const choices = menu.getByRole("region", { name: "Cast spells" });
  await expect(choices.getByRole("button")).toHaveCount(10);
  await expect(menu.getByRole("region", { name: "Activate abilities" }).getByRole("button")).toHaveCount(1);
  const firstRow = await choices.getByRole("button").evaluateAll((buttons) =>
    buttons.slice(0, 2).map((button) => button.getBoundingClientRect().y));
  expect(firstRow[0]).toBe(firstRow[1]);
  await page.setViewportSize({ width: 390, height: 700 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(390);
  await choices.getByRole("button", { name: "Cast playable card 10" }).click();
  await expect.poll(() => fixture.commands.map((command) => command.action_id)).toEqual(["cast:9"]);
});

test("expanded card chooser uses larger cards while keeping confirmation available", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 960 });
  const fixture = await table(page);
  const cards = Array.from({ length: 9 }, (_, index) => ({
    id: `A${index + 1}`, n: `Playable card ${index + 1}`, t: "Creature",
  }));
  await fixture.publish({ ...modal("discard-many", [{
    name: "cards", label: "Cards", control: "refs", required: true, minimum: 2, maximum: 2,
    options: cards.map(({ id, n }) => ({ label: n, value: id })),
  }], "discard_cards"), kind: "cleanup.discard" }, "active", [], cards);
  const tray = page.getByTestId("decision-panel");
  const expand = tray.getByRole("button", { name: "Expand choice", exact: true });
  if (await expand.isVisible()) await expand.click();
  const dialog = page.locator(".adaptive-decision-surface:modal");
  await expect(dialog).toBeVisible();
  const first = dialog.getByRole("button", { name: "Playable card 1", exact: true });
  expect((await first.boundingBox())!.width).toBeGreaterThan(140);
  expect((await dialog.locator(".card-choice-preview").boundingBox())!.width).toBeGreaterThan(285);
  await first.click();
  await dialog.getByRole("button", { name: "Playable card 2", exact: true }).click();
  const confirm = dialog.getByTestId("submit-choice");
  await expect(confirm).toBeInViewport();
  await page.setViewportSize({ width: 390, height: 760 });
  await expect(confirm).toBeInViewport();
  await expect(first).toHaveAttribute("aria-pressed", "true");
  await expect(confirm).toBeEnabled();
});
