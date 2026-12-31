import { createHash } from "node:crypto";
import { expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import type { CommandEnvelope, Decision, JsonValue } from "../src/generated/protocol";
import { canonicalizeState } from "./support/tableAuth";

const maul = { id: "A12", n: "Maul of the Skyclaves", t: "Artifact — Equipment" };
const sram = { id: "A14", n: "Sram, Senior Edificer", t: "Legendary Creature — Dwarf Advisor", p: 2, q: 2 };
const recruit = { id: "A15", n: "Recruit", t: "Creature — Soldier", p: 1, q: 1 };
const trigger = { id: "S3", n: maul.n, kind: "triggered_ability", ctl: "A",
  label: maul.n + " — When this Equipment enters, attach it to target creature you control.",
  trace: { source: { ref: maul.id, label: maul.n } } };

function decision(id: string, refs: string[], maximum = 1): Decision {
  // The single-target shape is the projected Maul trigger, including the
  // controller and creature constraints that keep it out of forced actions.
  const limits = { zones: ["battlefield"], categories: ["permanent"] };
  const group = { id: "target_0", ...limits, min: 1, max: maximum, legal_refs: refs, distinct: true,
    allow_reuse: false, different_from_groups: [] };
  const schema = { ...limits, controller: "you", creature: true, count: maximum, groups: [group], legal_refs: refs };
  return { id, cap: "cap:" + id, kind: "semantic.target", actor: "A", sim: 0, allow: ["choose"],
    ctx: { stack: trigger.id, prompt: "Choose legal targets for " + trigger.label, target_schema: schema },
    legal_actions: [{ id: "choose", action: "choose", form: { v: 1, submit_label: "Choose", fields: [
      { name: "targets", control: "targets", required: true, label: "Targets and modes",
        schema },
    ] } }] };
}

async function table(page: Page) {
  const room = "a".repeat(32), gameId = "b".repeat(32), guest = "c".repeat(32);
  await page.addInitScript(({room, guest}) => {
    sessionStorage.setItem("commander-room", room);
    localStorage.setItem("np:tabletop:v1:" + guest, JSON.stringify({ environment: "quiet", motion: false }));
  }, { room, guest });
  const commands: CommandEnvelope[] = [];
  let socket: WebSocketRoute | undefined;
  let revision = 0;
  const turn = { active: "A", priority: "A", seq: 5, phase: "precombat_main", step: "main" };
  const lifecycle = () => ({ game_id: gameId, room_id: room, status: "active", format_profile: "commander_duel",
    seat: "A", owner: true, spectator: false, role: "player", pending_principals: ["pilot:A"],
    game_over: false, active_player: "A", turn_sequence: turn.seq, phase: turn.phase, step: turn.step,
    state_revision: revision, persistence: { pending: false } });
  await page.route("**/api/v1/**", route => {
    const path = new URL(route.request().url()).pathname;
    const reply = (json: unknown) => route.fulfill({ json });
    if (path.endsWith("/system")) return reply({ card_data: { ready: true } });
    if (path.endsWith("/me")) return reply({ guest: { guest_id: guest, display_name: "Test", expires_at: "2099-01-01" } });
    if (path.endsWith("/table-preferences")) return reply({ guest_id: guest, preferences: { autoPass: false }, colors: null });
    if (path.endsWith("/rooms/" + room)) return reply({ room: { room_id: room, game_id: gameId, seat_count: 2,
      seats: [], status: "active", owner_guest_id: guest, format_profile: "commander_duel", spectator: false } });
    if (path.endsWith("/games/" + gameId)) return reply({ game: lifecycle() });
    if (path.endsWith("/commands")) {
      const command = route.request().postDataJSON();
      commands.push(command);
      return reply({ receipt: { decision_id: command.decision_id, command_id: command.command_id,
        code: "accepted", ok: true, state_changed: false, game_id: gameId, state_revision: revision, event_ids: [] } });
    }
    return route.fulfill({ status: 404 });
  });
  await page.routeWebSocket("**/api/v1/games/" + gameId + "/stream", stream => { socket = stream; });
  await page.goto("/tabletop");
  await expect.poll(() => !!socket).toBe(true);
  return { commands, async publish(offer: Decision | null, cards = [maul, sram], item: Record<string, JsonValue> = trigger) {
    revision++;
    const state = { game: { id: gameId }, turn, players: {
      A: { life: 40, in: 1, bf: cards, hand: [] }, B: { life: 40, in: 1, bf: [] },
    }, stack: [item] };
    socket!.send(JSON.stringify({ type: "projection", game: lifecycle(), packet: {
      v: "3.0", mode: "full", principal: "pilot:A", base: null, view_revision: revision, pkt: revision, state,
      view: createHash("sha256").update(canonicalizeState(state)).digest("hex").slice(0, 20),
      decision: offer, defs: [], events: [],
    } }));
    await expect(page.locator(".game-shell")).toHaveAttribute("data-view-revision", String(revision));
  }};
}

test("@browser-rules Maul points from the Equipment to the only eligible creature and shares the choice with the dock", async ({page}, info) => {
  const fixture = await table(page);
  await fixture.publish(decision("maul", [sram.id]));
  const field = page.getByTestId("meridian-field");
  const creature = field.locator('[data-scene-key][data-card-ref="A14"]');
  const panel = page.getByTestId("decision-panel");
  const check = panel.getByTestId("choice-target-A14");
  const arrow = page.getByTestId("target-arrow-layer");
  await expect(check).toBeVisible();
  await expect(check).not.toBeChecked();
  await expect(panel.getByTestId("submit-choice")).toBeDisabled();
  await expect(panel.getByText("Choose a highlighted target or use the list.")).toBeVisible();
  await expect(creature).toHaveAttribute("data-eligible-target", "true");
  await expect(arrow).toHaveAttribute("data-source-ref", maul.id);
  await expect(arrow).toHaveAttribute("data-arrow-count", "1");
  await expect(field.locator("canvas").first()).toBeVisible();
  await page.screenshot({ path: info.outputPath("maul-prompt.png") });
  const bounds = (await creature.boundingBox())!;
  await page.mouse.click(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2);
  await expect(check).toBeChecked();
  await expect(creature).toHaveAttribute("data-targeted", "true");
  await expect(field.locator('[data-scene-key][data-card-ref="A12"]')).not.toHaveAttribute("data-targeted", "true");
  await expect(page.getByTestId("hover-card-preview")).toHaveCount(0);
  await expect(arrow).toHaveAttribute("data-arrow-count", "1");
  await check.uncheck();
  await expect(creature).not.toHaveAttribute("data-targeted", "true");
  await creature.press("Enter");
  await expect(check).toBeChecked();
  expect(fixture.commands).toEqual([]);
  await panel.getByTestId("submit-choice").click();
  await expect.poll(() => fixture.commands).toHaveLength(1);
  expect(fixture.commands[0]).toMatchObject({ capability: "cap:maul", choices: { targets: { target_0: [sram.id] } } });
});

test("@browser-rules an ability from a lower attachment stays anchored to the visible pile", async ({ page }) => {
  const fixture = await table(page);
  const lower = { ...maul, at: sram.id };
  const top = { ...lower, id: "A22", n: "Steel Ring" };
  await fixture.publish(decision("lower", [recruit.id]), [sram, recruit, lower, top]);
  const field = page.getByTestId("meridian-field");
  const pile = field.locator('[data-attachment-refs~="A12"][data-attachment-refs~="A22"]');
  await expect(pile).toBeVisible();
  await expect(pile).toHaveAttribute("data-card-ref", top.id);
  const arrow = page.getByTestId("target-arrow-layer");
  await expect(arrow).toHaveAttribute("data-source-ref", lower.id);
  await expect(arrow).toHaveAttribute("data-arrow-count", "1");
  await field.locator('[data-scene-key="A15"]').press("Enter");
  await expect(page.getByTestId("choice-target-A15")).toBeChecked();
  expect(fixture.commands).toEqual([]);
});

test("@browser-rules a changed trigger drops stale picks, and a departed source uses its own stack row", async ({page}) => {
  const fixture = await table(page);
  await fixture.publish(decision("multiple", [sram.id, recruit.id]), [maul, sram, recruit]);
  const field = page.getByTestId("meridian-field");
  const arrow = page.getByTestId("target-arrow-layer");
  await expect(arrow).toHaveAttribute("data-source-ref", maul.id);
  await expect(arrow).toHaveAttribute("data-arrow-count", "1");
  await field.locator('[data-scene-key][data-card-ref="A14"]').press("Enter");
  await expect(page.getByTestId("submit-choice")).toContainText(sram.n);
  await fixture.publish(decision("new", [recruit.id]), [sram, recruit], { ...trigger, trace: {} });
  await expect(arrow).toHaveAttribute("data-source-ref", trigger.id);
  const next = page.getByTestId("choice-target-A15");
  await expect(next).not.toBeChecked();
  await field.locator('[data-scene-key][data-card-ref="A14"]').press("Enter");
  await expect(next).not.toBeChecked();
  expect(fixture.commands).toEqual([]);
  await fixture.publish(null);
  await expect(arrow).toHaveCount(0);
});

test.describe("Touch aiming", () => {
  test.use({ hasTouch: true, viewport: { width: 1024, height: 768 } });
  test("@browser-rules multi-target drafts allow taps, list edits and one explicit confirmation", async ({ page }) => {
    const fixture = await table(page);
    await fixture.publish(decision("two", [sram.id, recruit.id], 2), [maul, sram, recruit]);
    const field = page.getByTestId("meridian-field");
    await expect(field.locator("canvas").first()).toBeVisible();
    const panel = page.getByTestId("decision-panel");
    for (const id of [sram.id, recruit.id]) {
      const target = field.locator('[data-scene-key][data-card-ref="' + id + '"]');
      await expect(target).toHaveAttribute("data-eligible-target", "true");
      const box = (await target.boundingBox())!;
      await page.touchscreen.tap(box.x + box.width * .5, box.y + box.height * .5);
      await expect(panel.getByTestId("choice-target-" + id)).toBeChecked();
    }
    await expect(page.getByTestId("target-arrow-layer")).toHaveAttribute("data-arrow-count", "2");
    await panel.getByTestId("choice-target-" + sram.id).uncheck();
    await expect(field.locator('[data-scene-key][data-card-ref="A14"]')).not.toHaveAttribute("data-targeted", "true");
    expect(fixture.commands).toEqual([]);
    await panel.getByTestId("submit-choice").tap();
    await expect.poll(() => fixture.commands).toHaveLength(1);
    expect(fixture.commands[0].choices).toEqual({ targets: { target_0: [recruit.id] } });
  });
});
