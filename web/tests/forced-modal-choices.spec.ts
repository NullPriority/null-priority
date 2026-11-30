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
    async publish(decision: Decision | null, nextStatus: GameLifecycle["status"] = "active") {
      status = nextStatus;
      revision++;
      const state = { game: { id: gameId }, players: { A: { life: 40, in: 1 }, B: { life: 40, in: 1 } },
        stack: [], turn: { active: "A", phase: "precombat_main", priority: "A", seq: 1, step: "main" } };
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
