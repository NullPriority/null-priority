import { createHash } from "node:crypto";
import { chromium, expect, test, type Page, type WebSocketRoute } from "@playwright/test";
import type { DetectedLoop, GameLifecycle, LoopResponse, RewindProposalState, Room } from "../src/api";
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

async function table(page: Page, preferences: Record<string, JsonValue> = {}, activeSeat = "A") {
  let stream: WebSocketRoute | undefined;
  let revision = 0;
  let status: GameLifecycle["status"] = "active";
  let phase = "precombat_main";
  let step = "main";
  let loopVersion: number | undefined;
  let loopHolds: string[] | undefined;
  let loopResult: GameLifecycle["loop_result"];
  let currentLoop: DetectedLoop | null = null;
  let rewind: RewindProposalState | undefined;
  let rewindPause = false;
  let watching = false;
  let opponentEliminated = false;
  const rewindVotes: unknown[] = [];
  const talkMessages: { id: string; from_seat: string; to_seat: string; message: string }[] = [];
  const loopResponses: LoopResponse[] = [];
  const commands: CommandEnvelope[] = [];
  const decisionTimings: string[] = [];
  const priorityHolds: unknown[] = [];
  const bugReports: unknown[] = [];
  const room: Room = { room_id: roomId, owner_guest_id: guestId, game_id: gameId, status: "active", spectator: false,
    format_profile: "commander_duel", seat_count: 2, seats: [] };
  const lifecycle = (): GameLifecycle => ({
    game_id: gameId, room_id: roomId, format_profile: "commander_duel", status, state_revision: revision,
    loop_version: loopVersion, loop_holds: loopHolds, loop_result: loopResult,
    loop_pending: currentLoop !== null && currentLoop.stage !== "finished",
    seat: "A", spectator: false, role: "player", owner: true, can_stop: true, can_resume: false, rewind,
    created_at: "2026-11-28T12:00:00Z", updated_at: "2026-11-28T12:00:00Z", turn_sequence: 1,
    active_player: activeSeat, phase, step, pending_principals: ["pilot:A"],
    winner: null, game_over: false, draw: false,
    pause_reason: rewindPause ? { kind: "administrative_stop", label: "A rewind vote is open" } : null,
    commands: commands.length, decisions: 0, events: 0,
    persistence: { pending: false, pending_seconds: null, last_total_seconds: null,
      last_authoritative_seconds: null, last_derived_review_seconds: null },
  });
  await page.addInitScript((id) => sessionStorage.setItem("commander-room", id), roomId);
  await page.route("**/api/v1/**", async (route) => {
    switch (new URL(route.request().url()).pathname) {
      case "/api/v1/system": return route.fulfill({ json: { card_data: { ready: true } } });
      case "/api/v1/me": return route.fulfill({ json: { guest: { guest_id: guestId, display_name: "Fixture player", expires_at: "2099-01-01" } } });
      case "/api/v1/me/table-preferences": return route.fulfill({ json: { guest_id: guestId, preferences, colors: null } });
      case "/api/v1/rooms/" + roomId: return route.fulfill({ json: { room } });
      case "/api/v1/games/" + gameId: return route.fulfill({ json: { game: lifecycle() } });
      case "/api/v1/games/" + gameId + "/priority-holds": {
        const holds = route.request().postDataJSON();
        priorityHolds.push(holds);
        return route.fulfill({ json: { holds } });
      }
      case "/api/v1/bug-reports": {
        const report = route.request().postDataJSON();
        bugReports.push(report);
        return route.fulfill({ status: 202, json: { status: "queued", report_id: report.report_id } });
      }
      case "/api/v1/games/" + gameId + "/loop-shortcut": {
        if (route.request().method() === "POST") {
          const response = route.request().postDataJSON() as LoopResponse;
          loopResponses.push(response);
          if ("release_hold" in response) {
            loopHolds = [];
            loopVersion = (loopVersion ?? 0) + 1;
            stream!.send(JSON.stringify({ type: "lifecycle", game: lifecycle() }));
          }
        }
        return route.fulfill({ json: { loop: currentLoop } });
      }
      case "/api/v1/games/" + gameId + "/table-talk": {
        if (route.request().method() === "POST") {
          const body = route.request().postDataJSON();
          const note = { id: "table-note", from_seat: "A", to_seat: body.target, message: body.message };
          talkMessages.push(note);
          return route.fulfill({ json: { message: note } });
        }
        return route.fulfill({ json: { targets: ["C", "D"], messages: talkMessages } });
      }
      case "/api/v1/games/" + gameId + "/rewind/vote":
        rewindVotes.push(route.request().postDataJSON());
        return route.fulfill({ json: { proposal: rewind } });
      case "/api/v1/games/" + gameId + "/commands": {
        const command = route.request().postDataJSON() as CommandEnvelope;
        commands.push(command);
        decisionTimings.push(route.request().headers()["x-np-decision-timing"] ?? "");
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
    decisionTimings,
    loopResponses,
    rewindVotes,
    talkMessages,
    priorityHolds,
    bugReports,
    watchAsConceded(value: boolean) {
      watching = value;
    },
    setOpponentEliminated(value: boolean) {
      opponentEliminated = value;
    },
    showTurn(seat: string, nextPhase: string, nextStep: string) {
      activeSeat = seat;
      phase = nextPhase;
      step = nextStep;
    },
    showRewind(proposal: RewindProposalState) {
      rewind = proposal;
      stream!.send(JSON.stringify({ type: "lifecycle", game: lifecycle() }));
    },
    waitForRewind() {
      stream!.send(JSON.stringify({ type: "rewind_waiting" }));
    },
    restoreRewind(proposal: RewindProposalState) {
      rewind = proposal;
      revision = proposal.target.revision - 1;
    },
    pauseBeforeRewindArrives(proposal: RewindProposalState) {
      status = "paused";
      rewindPause = true;
      stream!.send(JSON.stringify({ type: "lifecycle", game: { ...lifecycle(), seat: null, rewind: undefined } }));
      rewind = proposal;
    },
    showLoop(loop: DetectedLoop | null, holds = loopHolds, result = loopResult) {
      currentLoop = loop;
      loopHolds = holds;
      loopResult = result;
      loopVersion = (loopVersion ?? 0) + 1;
      stream!.send(JSON.stringify({ type: "lifecycle", game: lifecycle() }));
    },
    async publish(decision: Decision | null, nextStatus: GameLifecycle["status"] = "active",
      stack: Record<string, JsonValue>[] = [], battlefield: Record<string, JsonValue>[] = [],
      opponentBattlefield?: Record<string, JsonValue>[], hand: Record<string, JsonValue>[] = [],
      opponentZones?: { lib_n: number; gy: Record<string, JsonValue>[]; ex?: Record<string, JsonValue>[];
        known_hand?: Record<string, JsonValue>[]; counters?: Record<string, number> }) {
      status = nextStatus;
      revision++;
      const state = { game: { id: gameId }, players: {
        A: { life: 40, in: watching ? 0 : 1, bf: battlefield, ...(watching ? {} : { hand }) },
        B: { life: 40, in: opponentEliminated ? 0 : 1, bf: opponentBattlefield ?? [], ...opponentZones },
        ...(opponentBattlefield ? { C: { life: 40, in: 1 }, D: { life: 40, in: 1 } } : {}),
      }, stack, turn: { active: activeSeat, phase, priority: "A", seq: 1, step } };
      const canonical = JSON.stringify(state, (_key, value: unknown) => {
        if (value === null || typeof value !== "object" || Array.isArray(value)) return value;
        const row = value as Record<string, unknown>;
        return Object.fromEntries(Object.keys(row).sort().map((key) => [key, row[key]]));
      });
      stream!.send(JSON.stringify({ type: "projection", game: lifecycle(), packet: {
        v: "3.0", mode: "full", principal: watching ? "spectator" : "pilot:A", base: null, view_revision: revision, pkt: revision,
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

test("remembers a trigger order only for the same visible abilities in this match", async ({ page }) => {
  const fixture = await table(page, { autoPass: true });
  const choice = (id: string, sentinel: string, rhystic: string, rhysticLabel = "Rhystic Study") => {
    const labels = [{ id: sentinel, label: "Esper Sentinel" }, { id: rhystic, label: rhysticLabel }];
    const refs = labels.map((row) => row.id);
    return {
      ...modal(id, [{ name: "triggers", control: "refs", required: true, ordered: true, minimum: 2, maximum: 2,
        options: labels.map((row) => ({ value: row.id, label: row.label })), default: refs }], ""),
      kind: "trigger.order", allow: ["order"], ctx: { triggers: labels, preview_cards: labels.map((row, index) => ({
        id: row.id, n: row.label, cid: index ? "00000002" : "00000001",
      })) },
    };
  };
  async function offer(id: string, one: string, two: string, label?: string) {
    const decision = choice(id, one, two, label);
    decision.legal_actions[0] = { ...decision.legal_actions[0], id: "order", action: "order" };
    await fixture.publish(decision);
  }

  await offer("first-order", "S1", "S2");
  const order = page.getByTestId("contextual-decision");
  await order.getByRole("button", { name: "Move trigger 2 earlier in resolution" }).click();
  await order.getByLabel("Remember this order for these triggers").check();
  await order.getByTestId("submit-choice").click();
  await expect.poll(() => fixture.commands.map((move) => move.choices.triggers)).toEqual([["S2", "S1"]]);
  await offer("second-order", "S15", "S19");
  await expect.poll(() => fixture.commands.map((move) => move.choices.triggers)).toEqual([["S2", "S1"], ["S19", "S15"]]);
  await fixture.publish(null);
  await offer("second-order", "S15", "S19");
  await offer("different-ability", "S28", "S29", "Different ability from Rhystic Study");
  await expect(order.getByLabel("Remember this order for these triggers")).toBeVisible();
  expect(fixture.commands).toHaveLength(2);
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

test("groups Frantic Search lands by owner when the same seat controls both", async ({ page }) => {
  const fixture = await table(page);
  const decision = modal("frantic-untap", [{ ...singletonCard, minimum: 0, maximum: 2, required: false,
    options: [{ label: "Island", value: "B17" }, { label: "Island", value: "A17" }],
  }], "choose_untap_lands");
  decision.ctx = { ...decision.ctx, prompt: "Untap up to 3 lands.", land_ownership: {
    A17: { owner: "A", controller: "A" }, B17: { owner: "B", controller: "A" },
  } };
  await fixture.publish(decision, "active", [], [
    { id: "A17", n: "Island", t: "Basic Land — Island", tap: 1 },
    { id: "B17", n: "Island", t: "Basic Land — Island", tap: 1, ctl: "A" },
  ]);

  const form = page.getByTestId("contextual-decision");
  const own = form.getByRole("group", { name: "Lands owned by Seat A" });
  const borrowed = form.getByRole("group", { name: "Lands owned by Seat B" });
  await expect(own.getByRole("checkbox", { name: "Island", exact: true })).toBeVisible();
  await borrowed.getByRole("checkbox", { name: "Island · Controlled by Seat A" }).check();
  await form.getByTestId("submit-choice").click();
  await expect.poll(() => fixture.commands.length).toBe(1);
  expect(fixture.commands[0].choices).toEqual({ objects: ["B17"] });
});

for (const onOwnTurn of [true, false]) {
  test(`dragging Boseiju ${onOwnTurn ? "offers land or Channel" : "opens Channel on an opponent's turn"}`, async ({ page }) => {
    const fixture = await table(page, { autoPass: false }, onOwnTurn ? "A" : "B");
    const land = { id: "land:A17", action: "play_land", label: "Play Boseiju as a land", card: "A17" };
    const channel = { id: "activate:A17:ab2", action: "activate", label: "Channel Boseiju", source: "A17", from: "hand",
      cost_summary: { discard_self: true, m: { C: 1, G: 1 } }, form: { v: 1, fields: [{ name: "targets", control: "targets",
        label: "Targets", required: true, schema: { groups: [{ id: "target_0", min: 1, max: 1,
          categories: ["permanent"], legal_refs: ["B19"] }] } }], submit_label: "Activate" } };
    await fixture.publish({ id: "boseiju-priority", kind: "priority", actor: "A", cap: "boseiju-cap", sim: 0,
      allow: onOwnTurn ? ["play_land", "activate"] : ["activate"], ctx: {}, legal_actions: onOwnTurn ? [land, channel] : [channel],
    }, "active", [], [], [{ id: "B19", n: "Sol Ring", t: "Artifact" }], [
      { id: "A17", n: "Boseiju, Who Endures", t: "Legendary Land" },
    ]);

    const boseiju = page.getByTestId("own-hand").locator('[data-card-ref="A17"]');
    await expect(boseiju).toHaveAttribute("draggable", "true");
    await boseiju.dragTo(page.getByTestId("own-battlefield"));
    const picker = page.getByRole("dialog", { name: "How should this card be used?" });
    if (onOwnTurn) {
      await expect(picker.getByRole("button", { name: /Channel Boseiju/ })).toBeVisible();
      expect(fixture.commands).toHaveLength(0);
      await picker.getByRole("button", { name: "Play Boseiju as a land" }).click();
      await expect.poll(() => fixture.commands.map((command) => command.action_id)).toEqual([land.id]);
    } else {
      await expect(picker).toHaveCount(0);
      const draft = page.getByTestId("public-action-draft");
      await expect(draft).toContainText("Channel Boseiju");
      expect(fixture.commands).toHaveLength(0);
      await page.getByTestId("player-B").locator('[data-card-ref="B19"]').click();
      await draft.getByTestId("submit-choice").click();
      await expect.poll(() => fixture.commands.map((command) => command.action_id)).toEqual([channel.id]);
      expect(fixture.commands[0].choices).toMatchObject({ targets: { target_0: ["B19"] } });
    }
  });
}

test("keeps battlefield bounds through phase, card and choice changes in the same turn", async ({ page }) => {
  await page.setViewportSize({ width: 1480, height: 920 });
  const fixture = await table(page, { autoPass: false }, "B");
  const hand = [{ id: "A5", n: "Mountain", t: "Basic Land — Mountain" }];
  const lands = [{ id: "B3", n: "Forest", t: "Basic Land — Forest", tap: 1 }];
  const boards = page.getByRole("region", { name: "Commander battlefield" }).locator(".player-board:visible");
  const bounds = () => boards.evaluateAll((items) => items.map((item) => {
    const { x, y, width, height } = item.getBoundingClientRect();
    return [x, y, width, height].map(Math.round);
  }));
  await fixture.publish(null, "active", [], [], lands, hand);
  await expect(boards).toHaveCount(4);
  const main = await bounds();

  fixture.showTurn("B", "combat", "declare_attackers");
  const choice = modal("board-stable-choice", [{ name: "name", label: "Name a card", control: "text", required: true }], "choose_name");
  await fixture.publish(choice, "active", [{ id: "S1", kind: "activated_ability", ctl: "B", label: "Choose a name" }],
    [{ ...hand[0], tap: 1 }], lands);
  await expect(page.getByTestId("contextual-decision")).toBeVisible();
  expect(await bounds()).toEqual(main);

  fixture.showTurn("A", "precombat_main", "main");
  await fixture.publish(null, "active", [], [], lands, hand);
  await expect.poll(bounds).not.toEqual(main);
  const yourTurn = await bounds();
  fixture.showTurn("A", "combat", "declare_attackers");
  await fixture.publish(null, "active", [], [], lands, hand);
  expect(await bounds()).toEqual(yourTurn);
});

test("keeps other permanents at a usable size when all four lanes are occupied", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 650 });
  const fixture = await table(page, { autoPass: false }, "B");
  const laneCards = [
    { id: "B1", n: "Forest", t: "Basic Land — Forest", tap: 1 },
    { id: "B2", n: "Elf", t: "Creature — Elf", p: 1, q: 1 },
    { id: "B3", n: "Karn", t: "Planeswalker — Karn", ctr: { loyalty: 3 } },
    { id: "B4", n: "Sol Ring", t: "Artifact", tap: 1 },
    { id: "B5", n: "Spelunking", t: "Enchantment" },
  ];
  await fixture.publish(null, "active", [], [], laneCards,
    [{ id: "A5", n: "Mountain", t: "Basic Land — Mountain" }]);
  const player = page.getByTestId("player-B");
  const support = player.getByRole("group", { name: "Other permanents", exact: true });
  const faces = support.locator(".battlefield-card-art");
  await expect(faces).toHaveCount(2);
  const before = await player.boundingBox();
  await support.scrollIntoViewIfNeeded();
  await expect.poll(() => faces.evaluateAll((items) => Math.min(...items.map((item) => {
    const { width, height } = item.getBoundingClientRect();
    return Math.round(Math.max(width, height));
  })))).toBeGreaterThanOrEqual(58);
  expect(await player.boundingBox()).toEqual(before);
});

test("Tainted Pact offers distinct Continue exiling and Take and stop actions", async ({ page }) => {
  const fixture = await table(page);
  for (const { card, ref, take } of [
    { card: "Deflecting Swat", ref: "A17", take: false },
    { card: "Island", ref: "A18", take: true },
  ]) {
    const decision = modal(`pact-${ref}`, [{ ...singletonCard, required: false, minimum: 0,
      options: [{ value: ref, label: card }] },
    ], "offer_repeated_library_exile_card");
    decision.ctx = { ...decision.ctx, objects: [{ id: ref, name: card }], prompt: "Put the exiled card into your hand or continue exiling." };
    await fixture.publish(decision);
    const form = page.getByTestId("contextual-decision");
    await expect(form.getByRole("button", { name: "Continue exiling" })).toBeVisible();
    await expect(form.getByRole("button", { name: `Take ${card} and stop` })).toBeVisible();
    await expect(form.getByRole("checkbox")).toHaveCount(0);
    expect(fixture.commands).toHaveLength(take ? 1 : 0);
    await form.getByRole("button", { name: take ? `Take ${card} and stop` : "Continue exiling" }).click();
    await expect.poll(() => fixture.commands.at(-1)?.choices).toEqual({ objects: take ? [ref] : [] });
  }
});

test("names visible replacement sources and leaves unrevealed sources unnamed", async ({ page }) => {
  const fixture = await table(page, { autoPass: false });
  const options = [
    { id: "one", label: "A27: enter tapped", source: "A27" },
    { id: "two", label: "A77: enter untapped", source: "A77" },
    { id: "hidden", label: "B91: enter tapped", source: "B91" },
    { id: "copy", label: "A56: enter as a copy of A98", source: "A56" },
    { id: "unknown-copy", label: "A56: enter as a copy of B91", source: "A56" },
  ];
  const choice = modal("entry-order", [{ name: "replacement", label: "Replacement", control: "select", required: true,
    options: options.map(({ id, label }) => ({ value: id, label })),
  }], "");
  choice.kind = "replacement.order";
  choice.ctx = { options, prompt: "Choose the next replacement or prevention effect." };
  await fixture.publish(choice, "active", [], [
    { id: "A77", n: "Spelunking", t: "Enchantment" }, { id: "A98", n: "Bitterblossom", t: "Kindred Enchantment" },
  ], undefined, [{ id: "A27", n: "Temple Garden", t: "Land — Forest Plains" },
    { id: "A56", n: "Estrid's Invocation", t: "Enchantment" }]);
  const form = page.getByTestId("contextual-decision");
  const list = form.getByRole("combobox", { name: /Replacement/ });
  await expect(list.getByRole("option")).toHaveText([
    "Temple Garden: enter tapped", "Spelunking: enter untapped", "Unrevealed source: enter tapped",
    "Estrid's Invocation: enter as a copy of Bitterblossom", "Estrid's Invocation: enter as a copy of an unavailable card",
  ]);
  await list.selectOption("two");
  await form.getByTestId("submit-choice").click();
  await expect.poll(() => fixture.commands[0]?.choices).toEqual({ replacement: "two" });
});

test("the stack shows a spell's exile origin without opening its trace", async ({ page }) => {
  const fixture = await table(page, { autoPass: false });
  await fixture.publish(null, "active", [
    { id: "S12", kind: "spell", ctl: "B", n: "Delayed Blast Fireball", label: "Delayed Blast Fireball", trace: { origin: "exile" } },
    { id: "S11", kind: "spell", ctl: "A", n: "Counterspell", label: "Counterspell", trace: { origin: "hand" } },
  ]);
  const stack = page.getByTestId("stack-panel");
  await expect(stack.locator('[data-stack-ref="S12"]')).toContainText("Cast from exile");
  await expect(stack.locator('[data-stack-ref="S11"]')).not.toContainText("Cast from exile");
  await expect(stack.getByTestId("stack-trace")).toHaveCount(0);
});

test("Aura choices name tokens and identify their owner and controller", async ({ page }) => {
  const fixture = await table(page, { autoPass: false });
  const options = [{ value: "T5", label: "T5" }, { value: "B1", label: "The First Sliver" }];
  const choice = modal("aura-token", [{ name: "aura_target", label: "Aura target", control: "ref", required: true, options }], "");
  choice.ctx.prompt = "Choose a legal subject for this Aura to enchant.";
  await fixture.publish(choice, "active", [], [{ id: "T5", n: "Faerie Rogue", t: "Token Creature — Faerie Rogue",
    tok: 1, ctl: "A", owner: "B" }], [{ id: "B1", n: "The First Sliver", t: "Legendary Creature — Sliver" }]);
  const select = page.getByRole("combobox", { name: "Aura target *" });
  await expect(select.getByRole("option")).toHaveText(["Faerie Rogue · Seat A controls, Seat B owns", "The First Sliver · Seat B"]);
  await select.selectOption("T5");
  await page.getByTestId("submit-choice").click();
  await expect.poll(() => fixture.commands[0]?.choices).toEqual({ aura_target: "T5" });
});

test("graveyard and exile use a wide portrait gallery and update the rules viewer on hover", async ({ page }) => {
  await page.setViewportSize({ width: 1920, height: 1080 });
  const fixture = await table(page);
  await page.route("**/api/v1/cards/*/image?**", (route) => route.fulfill({
    contentType: "image/svg+xml",
    body: '<svg xmlns="http://www.w3.org/2000/svg" width="63" height="88"><rect width="63" height="88" fill="green"/></svg>',
  }));
  const cards = (prefix: string, offset: number) => Array.from({ length: 36 }, (_, index) => ({
    id: `B${offset + index}`, cid: (offset + index).toString(16).padStart(8, "0"), n: `${prefix} ${index + 1}`,
    t: "Enchantment", o: `Rules for ${prefix} ${index + 1}.`,
  }));
  await fixture.publish(null, "active", [], [], [], [], { lib_n: 50, gy: cards("Graveyard card", 100), ex: cards("Exiled card", 200) });
  for (const zone of ["graveyard", "exile"]) {
    await page.getByTestId(`zone-B-${zone}`).click();
    const dialog = page.getByTestId("zone-browser");
    const grid = dialog.locator(".zone-card-grid");
    const tiles = grid.locator(".card-tile");
    await expect.poll(() => tiles.count()).toBeGreaterThanOrEqual(27);
    expect((await dialog.boundingBox())!.width).toBeGreaterThan(1400);
    const first = tiles.first();
    await expect(first.locator("img")).toBeVisible();
    const tileBox = (await first.boundingBox())!;
    const imageBox = (await first.locator("img").boundingBox())!;
    expect(imageBox.width).toBeGreaterThanOrEqual(98);
    expect(imageBox.width).toBeGreaterThan(tileBox.width - 4);
    await tiles.nth(3).hover();
    const expected = zone === "graveyard" ? "Rules for Graveyard card 33." : "Rules for Exiled card 4.";
    await expect(dialog.getByTestId("card-inspector-expanded").getByLabel("Oracle text")).toHaveText(expected);
    await dialog.getByRole("button", { name: "Close", exact: true }).click();
  }
});

for (const { controller, stop, passes } of [
  { controller: "A", stop: false, passes: true },
  { controller: "A", stop: true, passes: false },
  { controller: "B", stop: false, passes: false },
]) {
  test(`auto-pass ${passes ? "yields" : "holds"} with ${controller === "A" ? "your" : "an opponent's"} ability and ${stop ? "a stack stop" : "a legal response"}`, async ({ page }) => {
    const fixture = await table(page, { autoPass: true, holdNewStack: stop });
    await fixture.publish(null);
    const ability = { id: "S7", kind: "activated_ability", ctl: controller, label: "Search ability" };
    await fixture.publish({ id: "ability-priority", kind: "priority", actor: "A", cap: "ability-cap", sim: 0,
      allow: ["pass", "cast"], ctx: {}, legal_actions: [
        { id: "pass", action: "pass", label: "Pass" },
        { id: "cast:A50", action: "cast", label: "Cast Tear Asunder", card: "A50" },
      ] }, "active", [ability]);
    if (passes) {
      await expect.poll(() => fixture.commands.map((command) => command.action_id)).toEqual(["pass"]);
    } else {
      await expect(page.getByTestId("decision-panel").getByRole("button", { name: "Cast Tear Asunder" })).toBeVisible();
      await expect(page.getByTestId("decision-panel").getByRole("button", { name: "Resolve", exact: true })).toBeVisible();
      expect(fixture.commands).toHaveLength(0);
    }
  });
}

test("Pass turn resumes after a remembered draw and holds only for a new counterable spell", async ({ page }) => {
  const fixture = await table(page, { holdCounterableSpells: true });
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
  const afterTrigger = priority("after-trigger", [{ id: "cast", action: "cast", label: "Respond" }]);
  await fixture.publish({ ...afterTrigger, ctx: { counterable_spells: [tutor.id] } }, "active", [tutor]);
  await expect.poll(() => fixture.commands.length).toBe(3);
  expect(fixture.commands[2]).toMatchObject({ decision_id: "after-trigger", action_id: "pass", choices: { pass_turn_sequence: 1 } });
  const newSpell = { ...tutor, id: "S3", label: "Swan Song" };
  await fixture.publish({ ...afterTrigger, id: "new-spell", ctx: { counterable_spells: [newSpell.id, tutor.id] } },
    "active", [newSpell, tutor]);
  await expect(page.getByText("Priority held · Can counter Swan Song")).toBeVisible();
  expect(fixture.commands).toHaveLength(3);
  expect(fixture.decisionTimings).toEqual(Array(3).fill(expect.stringMatching(/^a:[0-9]+:[0-9]+$/)));
});

test("the battlefield shows linked exile, phasing, and player counters", async ({ page }) => {
  const fixture = await table(page);
  const touch = { id: "A10", n: "Touch the Spirit Realm", t: "Enchantment", linked_exile: ["B22"] };
  const phased = { id: "A11", n: "Phased creature", t: "Creature", phased_out: true };
  const held = { id: "B22", n: "Exiled commander", t: "Creature", cmd: 1 };
  const player = { lib_n: 80, gy: [], ex: [held], counters: { experience: 3 } };
  await fixture.publish(null, "active", [], [touch, phased], [], [], player);
  const board = page.getByTestId("player-A");
  const linked = board.getByRole("group", { name: "Cards associated with Touch the Spirit Realm" });
  await expect(linked.getByRole("button", { name: "Inspect Exiled commander" })).toBeVisible();
  await expect(board.locator('[data-card-ref="A11"][data-phased-out="true"]')).toContainText("Phased out");
  await expect(page.getByTestId("player-B").getByRole("group", { name: "Player counters" })).toContainText("3 experience");
  await fixture.publish(null, "active", [], [touch, phased], [], [], { ...player, ex: [] });
  await expect(linked).toHaveCount(0);
});

test("a deferred concession is confirmed and canceling it clears the server instruction", async ({ page }) => {
  const fixture = await table(page);
  await fixture.publish(null);
  await page.getByTestId("open-game-menu").click();
  await page.getByRole("button", { name: "Concede on my next turn" }).click();
  const dialog = page.getByRole("dialog", { name: "Concede on my next turn" });
  await dialog.getByRole("button", { name: "Schedule concession" }).click();
  await expect.poll(() => fixture.priorityHolds.at(-1)).toMatchObject({ resume_turn_after: 1, concede_on_return: true });
  await page.getByTestId("table-bottom-dock").getByRole("button", { name: "Cancel scheduled concession" }).click();
  await expect.poll(() => fixture.priorityHolds.at(-1)).not.toHaveProperty("concede_on_return");
  expect(fixture.commands).toHaveLength(0);
});

test("the game menu queues a public bug report against the current match", async ({ page }) => {
  const fixture = await table(page);
  await fixture.publish(null);
  await page.getByTestId("open-game-menu").click();
  await page.getByRole("button", { name: "Report a bug" }).click();
  const dialog = page.getByRole("dialog", { name: "Report a bug" });
  await dialog.getByLabel("Title").fill("Slow priority handoff");
  await dialog.getByLabel("What happened").fill("The end step took several seconds.");
  await dialog.getByRole("button", { name: "Queue report" }).click();
  await expect(dialog.getByRole("status")).toContainText("after the match");
  expect(fixture.bugReports).toEqual([expect.objectContaining({ game_id: gameId, title: "Slow priority handoff" })]);
});

test("retrying an unchanged report keeps its ID and editing starts a separate report", async ({ page }) => {
  const fixture = await table(page);
  const attempts: { report_id: string; description: string }[] = [];
  await page.route("**/api/v1/bug-reports", async (route) => {
    const report = route.request().postDataJSON();
    attempts.push(report);
    if (attempts.length < 3) {
      await route.fulfill({ status: 503, json: { detail: "Please retry your report." } });
    } else {
      await route.fulfill({ status: 202, json: { status: "queued", report_id: report.report_id } });
    }
  });
  await fixture.publish(null);
  await page.getByTestId("open-game-menu").click();
  await page.getByRole("button", { name: "Report a bug" }).click();
  const dialog = page.getByRole("dialog", { name: "Report a bug" });
  const description = dialog.getByLabel("What happened");
  const submit = dialog.getByRole("button", { name: "Queue report" });
  await dialog.getByLabel("Title").fill("Slow priority handoff");
  await description.fill("The end step took several seconds.");
  for (let attempt = 1; attempt <= 2; attempt++) {
    await submit.click();
    await expect.poll(() => attempts.length).toBe(attempt);
    await expect(dialog.getByRole("alert")).toContainText("Please retry");
  }
  await description.fill("The delay occurred during combat.");
  await submit.click();
  await expect(dialog.getByRole("status")).toContainText("after the match");
  expect(attempts[0].report_id).toBe(attempts[1].report_id);
  expect(attempts[2].report_id).not.toBe(attempts[1].report_id);
  expect(attempts[2].description).toBe("The delay occurred during combat.");
});

test("Auto-pass declines only a server-confirmed unaffordable trigger payment", async ({ page }) => {
  const fixture = await table(page);
  const stack = [{ id: "S1", kind: "triggered_ability", ctl: "B", label: "Esper Sentinel" }];
  const payment = (id: string, payable: boolean, eligible = false) => {
    const decision = modal(id, [{ name: "pay", control: "boolean", required: true,
      legal_values: payable ? [true, false] : [false] }], "offer_optional_mana_payment");
    return { ...decision, ctx: { ...decision.ctx, payable, stack: "S1",
      ...(eligible ? { allow_automatic_decline: true } : {}) } };
  };
  await fixture.publish(payment("can-pay", true), "active", stack);
  await expect(page.getByRole("radio", { name: "Pay", exact: true })).toBeVisible();
  await fixture.publish(payment("other-unaffordable-payment", false), "active", stack);
  await expect(page.getByRole("radio", { name: "Decline", exact: true })).toBeVisible();
  expect(fixture.commands).toHaveLength(0);
  await fixture.publish(payment("cannot-pay", false, true), "active", stack);
  await expect.poll(() => fixture.commands.map((command) => command.choices)).toEqual([{ pay: false }]);
  await fixture.publish(null);
  await page.getByTestId("auto-pass-toggle").click();
  await fixture.publish(payment("autopass-off", false, true), "active", stack);
  await expect(page.getByRole("radio", { name: "Decline", exact: true })).toBeVisible();
  expect(fixture.commands).toHaveLength(1);
});

test("shares the dock toolbar and resizes the right column and activity independently", async ({ page }) => {
  await page.setViewportSize({ width: 1500, height: 900 });
  const fixture = await table(page);
  await fixture.publish(null, "active", [], [{ id: "A19", n: "Sol Ring", t: "Artifact" }]);
  await page.locator('[data-card-ref="A19"]').hover();
  await expect(page.getByRole("region", { name: "Card viewer" }).getByTestId("card-inspector")).toContainText("Sol Ring");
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

test("a wide battlefield fits sparse permanent groups and lands without scrolling", async ({ page }) => {
  await page.setViewportSize({ width: 3840, height: 2160 });
  const fixture = await table(page);
  await fixture.publish(null, "active", [], [
    { id: "A1", n: "Commander", t: "Legendary Creature", p: 1, q: 4 },
    { id: "A2", n: "Planeswalker", t: "Legendary Planeswalker", l: 5 },
    { id: "A3", n: "Mana rock", t: "Artifact", tap: 1 },
    { id: "A4", n: "Second mana rock", t: "Artifact" },
    ...Array.from({ length: 7 }, (_, index) => ({ id: `L${index}`, n: `Land ${index}`, t: "Land", tap: index % 2 })),
  ]);
  const board = page.getByTestId("own-battlefield");
  await expect(board.locator(".battlefield-card")).toHaveCount(11);
  for (const viewport of [{ width: 3840, height: 2160 }, { width: 1920, height: 1080 }]) {
    await page.setViewportSize(viewport);
    await expect.poll(() => board.evaluate((field) => {
      const lane = (type: string) => field.querySelector(`.lane-${type}`)!.getBoundingClientRect();
      const creatures = lane("creatures"), planeswalkers = lane("planeswalkers"), support = lane("support"), lands = lane("lands");
      return {
        sharedRow: creatures.y === planeswalkers.y && creatures.y === support.y,
        leftToRight: creatures.x < support.x && support.x < planeswalkers.x,
        landsFit: lands.width > support.width && lands.y > support.y && lands.bottom <= field.getBoundingClientRect().bottom + 1,
        scroll: field.scrollHeight - field.clientHeight,
      };
    })).toEqual({ sharedRow: true, leftToRight: true, landsFit: true, scroll: 0 });
  }
  await page.setViewportSize({ width: 1080, height: 700 });
  await expect.poll(() => board.evaluate((field) => {
    const lanes = [...field.querySelectorAll(".battlefield-lane")].map((lane) => lane.getBoundingClientRect());
    return {
      stacked: lanes.every((lane, index) => index === 0 || lane.top > lanes[index - 1].top),
      scroll: field.scrollHeight - field.clientHeight,
    };
  })).toEqual({ stacked: true, scroll: 0 });
});

test("wide battlefield reserves room for tapping and uses a second row when it can keep cards larger", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 1200 });
  const fixture = await table(page);
  const cards = (count: number, tapped = false) => [
    ...Array.from({ length: count }, (_, index) => ({ id: `A${index + 1}`, n: `Creature ${index + 1}`,
      t: "Creature", p: 2, q: 2, tap: Number(tapped) })),
    { id: "Rock", n: "Mana rock", t: "Artifact" },
    { id: "Walker", n: "Planeswalker", t: "Legendary Planeswalker", l: 5 },
    { id: "Land", n: "Land", t: "Land" },
  ];
  const geometry = () => page.getByTestId("own-battlefield").evaluate((field) => {
    const sections = ["creatures", "support", "planeswalkers"].map((type) => {
      const section = field.querySelector(`.lane-${type}`)!;
      const bounds = section.getBoundingClientRect();
      return [bounds.left, bounds.top, bounds.width, bounds.height];
    });
    const lines = [...field.querySelectorAll(".lane-creatures .battlefield-packed-line")];
    const images = [...lines[0]?.querySelectorAll(".battlefield-card-art") ?? []].map((card) => card.getBoundingClientRect());
    return { sections, rows: lines.length, firstGap: images[1] && images[1].left - images[0].right,
      overflow: field.scrollHeight - field.clientHeight };
  });
  await fixture.publish(null, "active", [], cards(3));
  await expect.poll(async () => (await geometry()).rows).toBe(1);
  const before = await geometry();
  expect(before.firstGap).toBeLessThanOrEqual(10);
  await fixture.publish(null, "active", [], cards(3, true));
  await expect.poll(async () => (await geometry()).sections).toEqual(before.sections);
  await fixture.publish(null, "active", [], cards(14));
  await expect.poll(async () => (await geometry()).rows).toBe(2);
  const crowded = await geometry();
  await fixture.publish(null, "active", [], cards(14, true));
  await expect.poll(async () => (await geometry()).sections).toEqual(crowded.sections);
  expect((await geometry()).overflow).toBe(0);
});

test("private checkbox card choices show Oracle text and current counters in the full inspector", async ({ page }) => {
  const fixture = await table(page, { autoPass: false });
  await page.route("**/api/v1/cards/*/image?**", (route) => route.fulfill({
    contentType: "image/svg+xml", body: '<svg xmlns="http://www.w3.org/2000/svg" width="63" height="88"/>',
  }));
  const previews = [
    { id: "A51", n: "Ghostly Prison", cid: "00000051", t: "Enchantment", o: "Creatures can't attack you unless their controller pays {2}." },
    { id: "A53", n: "Counterspell", cid: "00000053", t: "Instant", o: "Counter target spell." },
  ];
  const decision = modal("private-examine-cards", [{ name: "cards", label: "Cards", control: "refs", minimum: 1, maximum: 1,
    options: previews.map((card) => ({ value: card.id, label: card.n })) }], "fixed_library_selection");
  decision.ctx.preview_cards = previews;
  await fixture.publish(decision, "active", [], []);
  await page.getByRole("checkbox", { name: "Ghostly Prison", exact: true }).hover();
  const hover = page.getByTestId("hover-card-preview");
  await expect(hover.getByLabel("Oracle text")).toContainText("Creatures can't attack you");
  await page.getByRole("checkbox", { name: "Counterspell", exact: true }).focus();
  await expect(hover.getByLabel("Oracle text")).toHaveText("Counter target spell.");
  await expect(page.getByRole("complementary", { name: "Stack, card viewer and game activity" }).getByText("Counter target spell.")).toBeVisible();
  const permanent = { id: "A72", n: "Test permanent", cid: "00000072", t: "Artifact", o: "Test effect.", ctr: { charge: 2 } };
  await fixture.publish(modal("visible-reference", [{ name: "objects", label: "Objects", control: "refs", minimum: 0, maximum: 1,
    options: [{ value: permanent.id, label: permanent.n }] }], "choose_permanent"), "active", [], [permanent]);
  await page.getByRole("checkbox", { name: "Test permanent", exact: true }).hover();
  await expect(hover.locator('[data-counter-name="charge"]')).toContainText("2");
  await expect(page.getByTestId("artwork-hover-preview")).toHaveCount(0);
  expect(fixture.commands).toHaveLength(0);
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
    id: `A${index + 1}`, n: `Playable card ${index + 1}`, t: "Creature", cid: index.toString(16).padStart(8, "0"),
  }));
  const faces = cards.map(({ cid, id }) => ({ seat: "A", oracle: cid, face: 0, asset: cid.padStart(64, "0"), path: `/discard-artwork/${id}` }));
  const webp = "UklGRjQAAABXRUJQVlA4ICgAAABwAQCdASoBAAEAAUAmJaACdAGIQAD+9j/YMttoff/JT/7yv9d2zAAA";
  let originals = 0;
  await page.route("**/artwork/status", (route) => route.fulfill({ json: { active: true, epoch: 0, saved_version: "1", approved_seats: ["A"] } }));
  await page.route("**/artwork/preload", (route) => route.fulfill({ json: { version: "1", faces, originals: [] } }));
  await page.route("**/discard-artwork/*", (route) => {
    const id = new URL(route.request().url()).pathname.split("/").at(-1);
    return route.fulfill({ json: { webp, card: { name: cards.find((card) => card.id === id)?.n, artwork_kind: "full_card" } } });
  });
  await page.route("**/artwork/image?**", (route) => {
    const id = new URL(route.request().url()).searchParams.get("reference");
    const card = cards.find((card) => card.id === id)!;
    const asset = card.cid.padStart(64, "0");
    return route.fulfill({ json: { asset, webp, card: { name: card.n, artwork_kind: "full_card" } } });
  });
  await page.route("**/api/v1/cards/*/image?**", (route) => { originals++; return route.abort(); });
  const discard = { ...modal("discard-many", [{
    name: "cards", label: "Cards", control: "refs", required: true, minimum: 2, maximum: 2,
    options: cards.map(({ id, n }) => ({ label: n, value: id })),
  }], "discard_cards"), kind: "cleanup.discard" };
  await fixture.publish(discard, "active", [], [], undefined, cards);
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
  await expect(first.locator("img")).toHaveAttribute("src", /^data:image\/webp/);
  expect(originals).toBe(0);
});

test("battlefield packs six permanents before paging and still pages crowded lanes", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 940 });
  const fixture = await table(page);
  const permanents = (count: number) => Array.from({ length: count }, (_, index) => ({
    id: `B${index + 1}`, n: `Permanent ${index + 1}`, t: "Creature", p: 2, q: 2,
    ...(index % 4 === 3 ? { tap: 1 } : {}),
  }));
  await fixture.publish(null, "active", [], [], permanents(6));
  const group = page.getByTestId("player-B").getByRole("group", { name: "Creatures", exact: true });
  const track = group.locator("[data-packed-battlefield]");
  const tiles = track.locator(".battlefield-card");
  await expect(tiles).toHaveCount(6);
  await expect(group.getByRole("button", { name: "Next Creatures page" })).toHaveCount(0);
  const footprints = await track.evaluate((row) => {
    const bounds = row.getBoundingClientRect();
    const slots = Array.from(row.querySelectorAll(".battlefield-card-slot"), (node) => node.getBoundingClientRect());
    return { rows: new Set(slots.map((slot) => Math.round(slot.top))).size,
      fits: slots.every((slot) => slot.right <= bounds.right + 1 && slot.bottom <= bounds.bottom + 1) };
  });
  expect(footprints.rows).toBeGreaterThanOrEqual(2);
  expect(footprints.fits).toBe(true);

  await fixture.publish(null, "active", [], [], permanents(32));
  const next = group.getByRole("button", { name: "Next Creatures page" });
  await expect(next).toBeVisible();
  const original = await tiles.first().getAttribute("data-card-ref");
  await next.click();
  await expect(tiles.first()).not.toHaveAttribute("data-card-ref", original!);
});

test("table talk sends advice to a selected Codex seat without issuing a move", async ({ page }) => {
  const fixture = await table(page);
  await fixture.publish(null);
  await page.locator(".table-talk-menu > summary").click();
  const menu = page.locator(".table-talk-popover");
  await menu.getByRole("combobox", { name: "Codex seat" }).selectOption("D");
  await menu.getByRole("textbox", { name: "Message" }).fill("Look at the available blockers first.");
  await menu.getByRole("button", { name: "Send message" }).click();
  await expect(menu.getByRole("status")).toContainText("Message queued for Seat D.");
  await expect(menu.getByRole("list", { name: "Table messages" })).toContainText("Look at the available blockers first.");
  expect(fixture.talkMessages[0].to_seat).toBe("D");
  expect(fixture.commands).toHaveLength(0);
});

test("Mindbreak Trap shows only eligible stacks of spells and makes a zero-target cast explicit", async ({ page }) => {
  const fixture = await table(page);
  const ability = { id: "S1", kind: "activated_ability", ctl: "B", label: "Doom Whisperer: Surveil 2" };
  const offered = (id: string, refs: string[]): Decision => ({
    id, kind: "priority", actor: "A", sim: 0, allow: ["cast"], cap: "opaque", ctx: {},
    legal_actions: [{ id: "cast:A50", action: "cast", card: "A50", label: "Cast Mindbreak Trap", form: {
      v: 1, fields: [{ name: "targets", label: "Targets and modes", control: "targets", required: true, schema: {
        groups: [{ id: "target_0", min: 0, max: 413, distinct: true, categories: ["spell"], legal_refs: refs }],
      } }],
    } }],
  });
  await fixture.publish(offered("empty", []), "active", [ability]);
  await page.getByTestId("action-cast:A50").click();
  const empty = page.getByTestId("decision-panel");
  await expect(empty).toContainText("No eligible spells on the stack");
  await expect(empty).not.toContainText("413");
  await expect(empty.getByRole("button", { name: "Cast with no targets" })).toBeEnabled();
  await empty.getByRole("button", { name: "Cancel", exact: true }).click();

  const spell = { id: "S2", kind: "spell", ctl: "B", label: "Targetable spell" };
  await fixture.publish(offered("one-spell", ["S2"]), "active", [spell, ability]);
  await page.getByTestId("action-cast:A50").click();
  const draft = page.getByTestId("public-action-draft");
  await expect(draft.getByTestId("optional-target-status")).toContainText("Choose up to 1 target");
  await draft.getByRole("button", { name: "Choose from list" }).click();
  const picker = page.getByRole("dialog", { name: "Choose targets", exact: true });
  await expect(picker.getByRole("checkbox", { name: /Targetable spell/ })).toBeVisible();
  await expect(picker.getByRole("checkbox", { name: /Doom Whisperer/ })).toHaveCount(0);
});

test("counterable spells interrupt Pass turn until the player releases the stop", async ({ page }) => {
  const fixture = await table(page, { autoPass: false, holdCounterableSpells: true });
  await fixture.publish(null);
  await page.getByRole("button", { name: "Pass turn", exact: true }).click();
  const spell = { id: "S1", label: "Answerable spell", kind: "spell", ctl: "B" };
  const priority: Decision = {
    id: "counter-window", kind: "priority", actor: "A", cap: "opaque", sim: 0, allow: ["pass"],
    ctx: { counterable_spells: ["S1"] }, legal_actions: [{ id: "pass", action: "pass" }],
  };
  await fixture.publish(priority, "active", [spell]);
  await expect(page.getByText("Priority held · Can counter Answerable spell")).toBeVisible();
  expect(fixture.commands).toHaveLength(0);
  await page.getByRole("button", { name: "Resolve", exact: true }).click();
  await expect.poll(() => fixture.commands.length).toBe(1);
  await fixture.publish({ ...priority, id: "after-release" }, "active", [spell]);
  await expect(page.getByText("Priority held · Can counter Answerable spell")).toHaveCount(0);
});

test("a rewind vote opens for the other human once for each proposal", async ({ page }) => {
  const fixture = await table(page);
  await fixture.publish(null, "paused");
  const dialog = page.getByRole("dialog", { name: "Rewind match" });
  const proposal: RewindProposalState = {
    id: "first-vote", status: "pending", from_revision: 35, from_turn: 4, proposer: "B",
    target: { command: 20, revision: 20, turn: 3, seat: "B", active_seat: "A", phase: "combat",
      step: "declare_blockers", decision: "combat.blockers", action: "block", turn_start: false, resolved: [] },
    voters: [{ name: "Fixture player", seat: "A" }, { name: "Other player", seat: "B" }],
    votes: { B: true },
  };
  fixture.showRewind(proposal);
  await expect(dialog).toBeVisible();
  await expect(dialog.getByText("Proposed by Other player", { exact: false })).toBeVisible();
  await expect(fixture.rewindVotes).toEqual([]);
  await dialog.getByRole("button", { name: "Close", exact: true }).click();
  fixture.showRewind(proposal);
  await expect(dialog).not.toBeVisible();
  fixture.showRewind({ ...proposal, id: "second-vote" });
  await expect(dialog).toBeVisible();
  await dialog.getByRole("button", { name: "Approve rewind" }).click();
  await expect.poll(() => fixture.rewindVotes).toEqual([{ proposal_id: "second-vote", approve: true }]);
});

test("recovers a missing rewind proposal and keeps the vote reachable from the pause banner", async ({ page }) => {
  const fixture = await table(page);
  await fixture.publish(null);
  const proposal: RewindProposalState = {
    id: "vote-after-pause", status: "pending", from_revision: 35, from_turn: 4, proposer: "B",
    target: { command: 20, revision: 20, turn: 3, seat: "B", active_seat: "B", phase: "precombat_main",
      step: "main", decision: "priority", action: "cast", resolved: [], public_cast: "Tainted Pact" },
    voters: [{ name: "Fixture player", seat: "A" }, { name: "Other player", seat: "B" }], votes: { B: true },
  };
  fixture.pauseBeforeRewindArrives(proposal);
  const dialog = page.getByRole("dialog", { name: "Rewind match" });
  await expect(dialog).toBeVisible();
  await expect(dialog).toContainText("Seat B · Before casting Tainted Pact");
  await expect(dialog).toContainText("1 of 2 human players approved.");
  await dialog.getByRole("button", { name: "Close", exact: true }).click();
  await expect(dialog).not.toBeVisible();
  await page.getByTestId("paused-banner").getByRole("button", { name: "Review rewind vote" }).click();
  await dialog.getByRole("button", { name: "Approve rewind" }).click();
  await expect.poll(() => fixture.rewindVotes).toEqual([{ proposal_id: proposal.id, approve: true }]);
});

test("a fresh connection explains a rewind while awaiting the restored table", async ({ page }) => {
  const fixture = await table(page, {}, "B");
  fixture.waitForRewind();
  await expect(page.getByRole("status").filter({ hasText: "Verifying the saved match" })).toBeVisible();
  await fixture.publish(null, "paused", [], [], [{ id: "B25", n: "Island", t: "Basic Land — Island" }]);
  await expect(page.getByTestId("player-B").locator('[data-card-ref="B25"]')).toBeVisible();
  await expect(page.getByTestId("game-status")).toHaveText("Paused");
  expect(fixture.commands).toHaveLength(0);
});

test("a completed rewind automatically returns the watching player to their paused seat", async ({ page }) => {
  const fixture = await table(page);
  fixture.watchAsConceded(true);
  await fixture.publish(null, "paused");
  await expect(page.getByTestId("watch-mode")).toBeVisible();
  const restored: RewindProposalState = {
    id: "restore-seat", status: "complete", timeline_id: "restore-seat", from_revision: 10, from_turn: 4, proposer: "B",
    target: { command: 7, revision: 7, turn: 3, seat: "A", active_seat: "A", phase: "precombat_main",
      step: "main", decision: "priority", action: "cast", resolved: [] },
    voters: [{ seat: "B", name: "Other player" }], votes: { B: true },
  };
  fixture.restoreRewind(restored);
  fixture.watchAsConceded(false);
  await fixture.publish(null, "paused", [], [{ id: "A52", n: "Plains", t: "Basic Land — Plains" }],
    undefined, [{ id: "A51", n: "Mountain", t: "Basic Land — Mountain" }]);
  await expect(page.getByTestId("watch-mode")).toHaveCount(0);
  await expect(page.getByTestId("own-hand").locator('[data-card-ref="A51"]')).toBeVisible();
  await expect(page.getByTestId("own-battlefield").locator('[data-card-ref="A52"]')).toBeVisible();
  await expect(page.getByTestId("game-status")).toHaveText("Paused");
  expect(fixture.commands).toHaveLength(0);
});

test("a rewind reveals the restored opponent battlefield even from a focused board", async ({ page }) => {
  const fixture = await table(page, { opponentView: "C" }, "B");
  fixture.setOpponentEliminated(true);
  await fixture.publish(null, "active", [], [], []);
  await expect(page.getByTestId("player-B")).toHaveCount(0);
  await page.getByRole("group", { name: "Battlefield views" }).getByRole("button", { name: "Seat C" }).click();
  fixture.restoreRewind({
    id: "restore-opponent", timeline_id: "restore-opponent", status: "complete", from_revision: 13, from_turn: 31,
    proposer: "A", target: { command: 7, revision: 7, turn: 30, seat: "B", active_seat: "B",
      phase: "beginning", step: "upkeep", decision: "priority", action: "pass", resolved: [] },
    voters: [{ seat: "A", name: "Fixture player" }], votes: { A: true },
  });
  fixture.setOpponentEliminated(false);
  await fixture.publish(null, "paused", [], [], [{ id: "B25", n: "Island", t: "Basic Land — Island" }]);
  await expect(page.getByTestId("player-B").locator('[data-card-ref="B25"]')).toBeVisible();
  await page.getByRole("group", { name: "Battlefield views" }).getByRole("button", { name: "Seat C" }).click();
  await expect(page.getByTestId("player-B")).toBeHidden();
});

test("the sidebar sizes a short stack to its entries and keeps the activity open on popout", async ({ page }) => {
  await page.setViewportSize({ width: 1520, height: 900 });
  const fixture = await table(page);
  await fixture.publish(null, "active", [{ id: "S1", label: "Short spell", kind: "spell", ctl: "B" }]);
  const sidebar = page.getByRole("complementary", { name: "Stack, card viewer and game activity" });
  const activity = sidebar.getByTestId("activity-panel");
  const stack = sidebar.getByTestId("stack-panel");
  const item = stack.locator(".stack-row");
  await expect(item).toBeVisible();
  const popup = page.waitForEvent("popup");
  await sidebar.getByRole("region", { name: "Card viewer" }).getByRole("button", { name: "Open in window" }).click();
  const viewer = await popup;
  try {
    await expect(viewer.getByTestId("card-inspector-expanded")).toBeVisible();
    await expect(activity.getByRole("list", { name: "Recent activity" })).toBeVisible();
    await expect.poll(async () => {
      const [panel, row] = await Promise.all([stack.boundingBox(), item.boundingBox()]);
      return panel!.y + panel!.height - row!.y - row!.height;
    }).toBeLessThan(24);
    await stack.getByRole("button", { name: "Minimize stack" }).click();
    await expect(stack).toHaveCount(0);
    await expect.poll(async () => (await activity.boundingBox())!.height / (await sidebar.boundingBox())!.height)
      .toBeGreaterThan(.85);
  } finally {
    await viewer.close();
  }
});

test("recent activity fills the sidebar when the card viewer has no card", async ({ page }) => {
  await page.setViewportSize({ width: 1520, height: 900 });
  const fixture = await table(page);
  await fixture.publish(null);
  const sidebar = page.getByRole("complementary", { name: "Stack, card viewer and game activity" });
  const viewer = sidebar.getByRole("region", { name: "Card viewer" });
  const activity = sidebar.getByTestId("activity-panel");
  await expect(viewer.getByTestId("card-inspector")).toHaveCount(0);
  const log = activity.getByRole("list", { name: "Recent activity" });
  await expect.poll(async () => {
    const [rail, panel, controls] = await Promise.all([sidebar.boundingBox(), activity.boundingBox(), viewer.boundingBox()]);
    return rail!.height - panel!.height - controls!.height;
  }).toBeLessThan(20);
  await expect.poll(async () => {
    const [panel, entries] = await Promise.all([activity.boundingBox(), log.boundingBox()]);
    return panel!.y + panel!.height - entries!.y - entries!.height;
  }).toBeLessThan(32);

  await fixture.publish(null, "active", [], [{ id: "A19", n: "Sol Ring", t: "Artifact" }]);
  await page.locator('[data-card-ref="A19"]').hover();
  await expect(viewer.getByTestId("card-inspector")).toContainText("Sol Ring");
});

test("mixed tapped creatures stay in place as lane overflow changes", async ({ baseURL }) => {
  const browser = await chromium.launch({ ignoreDefaultArgs: ["--hide-scrollbars"], args: ["--disable-features=OverlayScrollbar"] });
  try {
    const page = await browser.newPage({ baseURL, viewport: { width: 1450, height: 900 } });
    const fixture = await table(page);
    await page.addStyleTag({ content: `
      #root [data-packed-battlefield] {
        position: relative;
        flex: none;
        inline-size: 990px;
        block-size: 220px;
        scrollbar-width: auto;
      }
    ` });
    await fixture.publish(null, "active", [], Array.from({ length: 5 }, (_, index) => ({
      id: `A${index + 60}`, n: `Creature ${index + 1}`, t: "Creature", p: 3, q: 3,
      tap: index === 4 ? 0 : 1,
    })), []);
    const track = page.getByTestId("player-A").getByRole("group", { name: "Creatures", exact: true })
      .locator("[data-packed-battlefield]");
    await expect(track.locator(".battlefield-card-slot")).toHaveCount(5);
    const measurements = await track.evaluate(async (lane) => {
      const settle = async () => {
        for (let frame = 0; frame < 5; frame++) await new Promise(requestAnimationFrame);
      };
      const measure = () => {
        const card = lane.querySelector(".battlefield-card-slot:last-of-type")!.getBoundingClientRect();
        const bounds = lane.getBoundingClientRect();
        return { width: lane.clientWidth, scroll: lane.scrollHeight > lane.clientHeight,
          last: [Math.round(card.left - bounds.left), Math.round(card.top - bounds.top)] };
      };
      await settle();
      const before = measure();
      const extra = lane.ownerDocument.createElement("span");
      extra.style.cssText = "position:absolute;top:100%;height:12px;width:1px;pointer-events:none";
      lane.appendChild(extra);
      await settle();
      const during = measure();
      extra.remove();
      await settle();
      return { before, during, after: measure() };
    });
    expect(measurements.before.scroll).toBe(false);
    expect(measurements.during.scroll).toBe(true);
    expect(measurements.during.width).toBe(measurements.before.width);
    expect(measurements.during.last).toEqual(measurements.before.last);
    expect(measurements.after).toEqual(measurements.before);
  } finally {
    await browser.close();
  }
});

test("crowded creatures with an attachment leave every card accessible after resizing", async ({ page }) => {
  await page.setViewportSize({ width: 1678, height: 1020 });
  const fixture = await table(page);
  const creatures = ["Henzie", "Broadside Bombardiers", "Orcish Bowmasters", "Formidable Speaker",
    "Badgermole Cub", "Orc Army", "Protean Hulk", "Imperial Recruiter"];
  const battlefield = [
    ...creatures.map((n, index) => ({ id: `B${index + 1}`, n, t: "Creature", p: 2, q: 2, cid: `creature-${index}` })),
    ...Array.from({ length: 8 }, (_, index) => ({ id: `B${20 + index}`, n: `Land ${index + 1}`, t: "Land", tap: index % 2 })),
    { id: "B30", n: "Attached card", t: "Artifact", at: "B7" },
    { id: "B31", n: "Support permanent", t: "Artifact" },
  ];
  await fixture.publish(null, "active", [], [], battlefield);
  await page.getByRole("button", { name: "Seat B", exact: true }).click();
  const group = page.getByTestId("player-B").getByRole("group", { name: "Creatures", exact: true });
  const track = group.locator("[data-packed-battlefield]");
  const recruiter = track.getByRole("button", { name: "Inspect Imperial Recruiter", exact: true });
  for (const [width, height] of [[1678, 1020], [1412, 900], [1190, 808], [940, 660], [670, 550]]) {
    await page.setViewportSize({ width, height });
    const previous = group.getByRole("button", { name: "Previous Creatures page" });
    const next = group.getByRole("button", { name: "Next Creatures page" });
    while (await previous.count() && await previous.isEnabled()) await previous.click();
    for (let pageIndex = 0; pageIndex < creatures.length; pageIndex++) {
      await expect.poll(() => track.evaluate((row) => {
        const bounds = row.getBoundingClientRect();
        return Array.from(row.querySelectorAll(".battlefield-card-art")).flatMap((node) => {
          const face = node.getBoundingClientRect();
          if (face.bottom <= bounds.bottom + 1 && face.right <= bounds.right + 1) return [];
          return [{
            card: node.closest("[data-card-ref]")?.getAttribute("data-card-ref"),
            face: [face.width, face.height, face.right, face.bottom],
            track: [bounds.width, bounds.height, bounds.right, bounds.bottom],
          }];
        });
      }), { message: `Card faces must fit within their lane at ${width}×${height}` }).toEqual([]);
      if (await recruiter.count()) break;
      await expect(next).toBeEnabled();
      await next.click();
    }
    const face = recruiter.locator(".battlefield-card-art");
    await face.scrollIntoViewIfNeeded();
    await expect(face).toBeInViewport({ ratio: .99 });
    const stats = recruiter.getByTestId("card-current-stats");
    await stats.scrollIntoViewIfNeeded();
    await expect(stats).toBeInViewport({ ratio: .99 });
  }
});

test("Pass turn holds for a legal response that can save a threatened permanent", async ({ page }) => {
  const fixture = await table(page);
  const creature = { id: "A1", n: "Threatened creature", t: "Creature", p: 2, q: 2 };
  const shield = { id: "A2", n: "Protection source", t: "Artifact" };
  const destroy = { id: "S1", kind: "spell", ctl: "B", n: "Targeted destroy spell",
    o: "Destroy target creature.", targets: [creature.id] };
  const protection = (ref: string) => ({
    id: "activate:A2:0", action: "activate", source: shield.id,
    label: "Protection source — Target creature gains indestructible until end of turn.",
    form: { v: 1, fields: [{ name: "targets", control: "targets", required: true,
      schema: { groups: [{ id: "target", min: 1, max: 1, legal_refs: [ref] }] } }], submit_label: "Activate" },
  });
  const priority = (id: string, offered: Decision["legal_actions"][number]): Decision => ({
    id, kind: "priority", actor: "A", sim: 0, allow: ["pass", "activate"], cap: `cap:${id}`, ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }, offered],
  });
  await fixture.publish(priority("yield-start", protection(creature.id)), "active", [], [creature, shield]);
  await page.getByRole("button", { name: "Pass turn", exact: true }).click();
  await expect.poll(() => fixture.commands.length).toBe(1);
  await fixture.publish(priority("threat-present", protection(creature.id)), "active", [destroy], [creature, shield]);
  await expect(page.getByText("Priority held · Possible response to protect Threatened creature", { exact: true })).toBeVisible();
  expect(fixture.commands).toHaveLength(1);
  await page.getByRole("button", { name: "Pass turn anyway", exact: true }).click();
  await expect.poll(() => fixture.commands.length).toBe(2);
  await fixture.publish(priority("wrong-target", protection(shield.id)), "active", [{ ...destroy, id: "S2" }], [creature, shield]);
  await expect.poll(() => fixture.commands.map((command) => command.decision_id))
    .toEqual(["yield-start", "threat-present", "wrong-target"]);
});

test("double-clicking the table handles fits the hand and toggles panel sizes", async ({ page }) => {
  await page.setViewportSize({ width: 2000, height: 900 });
  const fixture = await table(page);
  const cards = Array.from({ length: 4 }, (_, index) => ({
    id: `A${index + 1}`, n: `Hand card ${index + 1}`, t: "Creature",
  }));
  await fixture.publish(null, "active", [], [], undefined, cards);
  const hand = page.getByTestId("hand-panel");
  const divider = page.getByRole("separator", { name: "Resize hand and action panels" });
  await divider.dblclick();
  await expect(page.getByTestId("table-bottom-dock")).toHaveAttribute("data-manual-hand-width", "true");
  const width = (await hand.boundingBox())!.width;
  const height = (await hand.boundingBox())!.height;
  await hand.getByRole("button", { name: "Resize hand", exact: true }).dblclick();
  await expect.poll(async () => (await hand.boundingBox())!.height).toBeGreaterThan(height);
  await divider.dblclick();
  await expect(page.getByTestId("table-bottom-dock")).not.toHaveAttribute("data-manual-hand-width", "true");
  await expect.poll(async () => (await hand.boundingBox())!.width).toBeLessThan(width);

  const rail = page.getByRole("separator", { name: "Resize the right column" });
  await rail.dblclick();
  await expect(rail).toHaveAttribute("aria-valuenow", "520");
  await rail.dblclick();
  await expect(rail).toHaveAttribute("aria-valuenow", "270");
  const activity = page.getByRole("separator", { name: "Resize recent activity" });
  await activity.dblclick();
  await expect(activity).toHaveAttribute("aria-valuenow", "640");
  await activity.dblclick();
  await expect(activity).toHaveAttribute("aria-valuenow", "260");
});

test("raising a wide hand grows printed cards beyond the old width cap", async ({ page }) => {
  await page.setViewportSize({ width: 2000, height: 1200 });
  const fixture = await table(page);
  const cards = Array.from({ length: 5 }, (_, index) => ({
    id: `A${index + 1}`, n: `Hand card ${index + 1}`, t: "Creature",
  }));
  await fixture.publish(null, "active", [], [], undefined, cards);
  await page.getByRole("separator", { name: "Resize hand and action panels" }).dblclick();

  const tiles = page.getByTestId("own-hand").locator(".card-tile");
  const handle = page.getByRole("button", { name: "Resize hand", exact: true });
  await expect(tiles).toHaveCount(5);
  const initial = (await tiles.first().boundingBox())!;
  await handle.hover();
  const drag = (await handle.boundingBox())!;
  const x = drag.x + drag.width / 2;
  const y = drag.y + drag.height / 2;
  await page.mouse.down();
  await page.mouse.move(x, y - 240, { steps: 8 });
  await page.mouse.up();
  await expect.poll(async () => (await tiles.first().boundingBox())!.width).toBeGreaterThan(200);

  const wider = (await tiles.first().boundingBox())!;
  expect(wider.width - initial.width).toBeCloseTo((wider.height - initial.height) * 63 / 88, -1);
  await expect(tiles).toHaveCount(5);
});

test("offers detected repeats and lets an opponent hold after the last repeat", async ({ page }) => {
  const fixture = await table(page);
  await fixture.publish(null);
  const offer: DetectedLoop = {
    id: "loop-offer", revision: 1, proposer: "A", target: "B", max_repeats: 7,
    repeat_count: null, responses: {}, stage: "offer", held: [],
  };
  fixture.showLoop(offer);
  const prompt = page.getByTestId("detected-loop");
  await expect(prompt.getByRole("heading")).toHaveText("Damage loop");
  await prompt.getByLabel("Repeat count").fill("8");
  await expect(prompt.getByRole("button", { name: "Offer shortcut" })).toBeDisabled();
  await prompt.getByLabel("Repeat count").fill("3");
  await prompt.getByRole("button", { name: "Offer shortcut" }).click();
  await expect.poll(() => fixture.loopResponses).toEqual([{ id: offer.id, repeat_count: 3, approve_interval: true }]);

  const consent: DetectedLoop = {
    ...offer, id: "opponent-loop", proposer: "B", target: "A", repeat_count: 3, stage: "consent",
  };
  fixture.showLoop(consent);
  await expect(prompt.getByLabel("Hold after repeat")).toHaveValue("3");
  await prompt.getByRole("button", { name: "Approve up to this hold" }).click();
  await expect.poll(() => fixture.loopResponses.at(-1)).toEqual({
    id: consent.id, pass_repeats: 3, hold_after: true,
  });

  fixture.showLoop({ ...consent, stage: "finished", held: ["A"] }, ["A"]);
  await expect(prompt.getByRole("heading")).toHaveText("Priority held after the loop");
  fixture.showLoop(null);
  await fixture.publish({
    id: "after-loop", kind: "priority", actor: "A", sim: 0, allow: ["pass"], cap: "cap:after-loop",
    ctx: {}, legal_actions: [{ id: "pass", action: "pass" }],
  });
  await expect(page.getByTestId("decision-panel")).toHaveAttribute("data-decision-id", "after-loop");
  await expect(page.getByTestId("decision-panel").getByRole("button", { name: /continue|pass/i })).toBeVisible();
  expect(fixture.commands).toHaveLength(0);
  await prompt.getByRole("button", { name: "Release loop hold" }).click();
  await expect(prompt).toHaveCount(0);
  expect(fixture.loopResponses.at(-1)).toEqual({ release_hold: true });
  await expect.poll(() => fixture.commands.map(({ decision_id }) => decision_id)).toEqual(["after-loop"]);
});

test("life highlights follow the next stack item instead of a covered target", async ({ page }) => {
  const fixture = await table(page);
  const ping = { id: "ping", ctl: "A", kind: "activated_ability", label: "Walking Ballista", targets: ["B"] };
  const untargeted = { id: "trigger", ctl: "A", kind: "triggered_ability", label: "Undying", targets: [] };
  const life = page.locator('.life[data-player-ref="B"]');
  await fixture.publish(null, "active", [ping]);
  await expect(life).toHaveClass(/target-highlight/);
  await fixture.publish(null, "active", [untargeted, ping]);
  await expect(life).not.toHaveClass(/target-highlight/);
  await fixture.publish(null, "active", [ping]);
  await expect(life).toHaveClass(/target-highlight/);
  await fixture.publish(null, "active", []);
  await expect(life).not.toHaveClass(/target-highlight/);
});

test("shows the complete ordered loop plan and uses an absolute hold count", async ({ page }) => {
  const fixture = await table(page);
  await fixture.publish(null);
  const offer: DetectedLoop = {
    id: "endgame-loop", revision: 1, proposer: "A", target: "B", max_repeats: 7,
    repeat_count: null, eligible_targets: ["B", "C", "D"], responses: {}, stage: "offer", held: [],
  };
  fixture.showLoop(offer);
  const prompt = page.getByTestId("detected-loop");
  await prompt.getByLabel("Plan a loop for each remaining opponent").check();
  await prompt.getByLabel("Opponent 1").selectOption("C");
  await prompt.getByRole("button", { name: "Offer shortcut" }).click();
  await expect.poll(() => fixture.loopResponses.at(-1)).toEqual({ id: offer.id, targets: ["C", "B", "D"], approve_interval: true });

  const endgame: DetectedLoop = {
    ...offer, id: "opponents-endgame-loop", proposer: "D", target: "C", repeat_count: 15, stage: "consent",
    segments: [{ target: "C", repeats: 6 }, { target: "B", repeats: 5 }, { target: "A", repeats: 4 }],
  };
  fixture.showLoop(endgame);
  await expect(prompt.getByTestId("loop-repeat-total")).toHaveText("15 repeats selected");
  await expect(prompt.getByRole("listitem").first()).toHaveText("Seat C · 6 repeats");
  await prompt.getByLabel("Hold after repeat").fill("7");
  await expect(prompt.getByText("Request ordinary priority after 7 of 15 repeats.")).toBeVisible();
  await prompt.getByRole("button", { name: "Approve up to this hold" }).click();
  await expect.poll(() => fixture.loopResponses.at(-1)).toEqual({
    id: "opponents-endgame-loop", pass_repeats: 7, hold_after: true,
  });
  fixture.showLoop({ ...endgame, stage: "executing", responses: { A: 7, B: 11, C: 15 } });
  await expect(prompt.getByRole("status")).toHaveText("Applying 7 of 15 selected repeats…");
  const reason = "Seat B requested ordinary priority before the shortcut.";
  fixture.showLoop(null, [], { id: endgame.id, selected: 15, completed: 0, reason });
  await expect(page.getByText(reason)).toBeVisible();
  await page.getByRole("button", { name: "Dismiss loop result" }).click();
  await expect(page.getByText(reason)).toHaveCount(0);
});

test("can request priority at a named step of the next repeat", async ({ page }) => {
  const fixture = await table(page);
  await fixture.publish(null);
  fixture.showLoop({
    id: "named-priority-window", revision: 1, proposer: "D", target: "B",
    max_repeats: 15, repeat_count: 15, responses: {}, stage: "consent", held: [], interval_consent: true,
    steps: [
      { source: "D1", description: "{T}: Activate the demonstrated ability." },
      { source: "D1", description: "Resolve undying.", window: "undying" },
      { source: "D2", description: "Resolve the damage ability.", window: "damage" },
    ],
  });
  const prompt = page.getByTestId("detected-loop");
  await expect(prompt.getByRole("img", { name: "tap" })).toBeVisible();
  await expect(prompt.getByRole("button", { name: "Approve all 15 repeats" })).toBeInViewport();
  await prompt.getByLabel("Priority window").selectOption("undying");
  await prompt.getByLabel("Hold during repeat").fill("11");
  await expect(prompt.getByText("Request priority at the selected window in repeat 11.")).toBeVisible();
  await prompt.getByRole("button", { name: "Approve up to this hold" }).click();
  await expect.poll(() => fixture.loopResponses.at(-1)).toEqual({
    id: "named-priority-window", pass_repeats: 10, hold_step: "undying", approve_interval: true,
  });
});

test("shows the tokens produced by the demonstrated repeat", async ({ page }) => {
  const fixture = await table(page);
  await fixture.publish(null);
  fixture.showLoop({
    id: "token-loop", revision: 1, kind: "tokens", tokens: ["Pestermite"], proposer: "A", target: null,
    max_repeats: 200, repeat_count: null, eligible_targets: [], responses: {}, stage: "offer", held: [],
  });
  const prompt = page.getByTestId("detected-loop");
  await expect(prompt.getByRole("heading", { name: "Token loop" })).toBeVisible();
  await expect(prompt.getByText("Seat A creates Pestermite tokens each repeat.")).toBeVisible();
  await prompt.getByLabel("Repeat count").fill("12");
  await prompt.getByRole("button", { name: "Offer shortcut" }).click();
  await expect.poll(() => fixture.loopResponses.at(-1)).toEqual({ id: "token-loop", repeat_count: 12, approve_interval: true });
});

test("offers a bounded mana loop with the verified gain per repeat", async ({ page }) => {
  const fixture = await table(page);
  const druid = { id: "A1", n: "Devoted Druid", t: "Creature", o: "{T}: Add {G}." };
  await fixture.publish(null, "active", [], [druid]);
  fixture.showLoop({
    id: "mana-loop", revision: 1, kind: "mana", mana_gain: { G: 1 }, proposer: "A", target: null,
    max_repeats: 200, repeat_count: null, eligible_targets: [], responses: {}, stage: "offer", held: [],
    steps: [{ source: druid.id, description: "Add one green mana." }],
  });
  const prompt = page.getByTestId("detected-loop");
  await expect(prompt.getByRole("heading", { name: "Mana loop" })).toBeVisible();
  await expect(prompt.getByRole("img", { name: "green mana" })).toBeVisible();
  await prompt.getByRole("button", { name: "Devoted Druid" }).hover();
  await expect(page.getByTestId("hover-card-preview")).toContainText("Add");
  await expect(prompt.getByLabel("Plan a loop for each remaining opponent")).toHaveCount(0);
  await prompt.getByLabel("Repeat count").fill("100");
  await prompt.getByRole("button", { name: "Offer shortcut" }).click();
  await expect.poll(() => fixture.loopResponses.at(-1)).toEqual({ id: "mana-loop", repeat_count: 100, approve_interval: true });
});

test("shows entry damage alongside the blink loop mana gain", async ({ page }) => {
  const fixture = await table(page);
  const tremors = { id: "A1", n: "Impact Tremors", t: "Enchantment", o: "Deal 1 damage to each opponent." };
  await fixture.publish(null, "active", [], [tremors]);
  fixture.showLoop({
    id: "blink-ping", revision: 1, kind: "mana", mana_gain: { U: 3 }, proposer: "A", target: null,
    entry_damage: { source: tremors.id, amount: 1, opponents: ["B", "C", "D"] },
    max_repeats: 197, repeat_count: null, eligible_targets: [], responses: {}, stage: "offer", held: [],
    steps: [{ source: tremors.id, description: "Deal 1 damage to each opponent.", window: "return-trigger-2" }],
  });
  const prompt = page.getByTestId("detected-loop");
  await expect(prompt.getByRole("heading", { name: "Blink and damage loop" })).toBeVisible();
  await expect(prompt.getByRole("img", { name: "blue mana" })).toBeVisible();
  await expect(prompt.getByTestId("loop-entry-damage")).toHaveText("Each repeat deals 1 damage to seats B, C, D.");
  await expect(prompt.getByRole("button", { name: "Impact Tremors" })).toBeVisible();
});

test("shows the token and damage caused by one repeat", async ({ page }) => {
  const fixture = await table(page);
  const tremors = { id: "A1", n: "Impact Tremors", t: "Enchantment", o: "Deal 1 damage to each opponent." };
  await fixture.publish(null, "active", [], [tremors]);
  fixture.showLoop({
    id: "token-ping", revision: 1, kind: "tokens", tokens: ["Pestermite"], proposer: "A", target: null,
    entry_damage: { source: tremors.id, amount: 1, opponents: ["B", "C", "D"] },
    max_repeats: 197, repeat_count: null, eligible_targets: [], responses: {}, stage: "offer", held: [],
    steps: [{ source: tremors.id, description: "Deal 1 damage to each opponent.", window: "return-trigger-1" }],
  });
  const prompt = page.getByTestId("detected-loop");
  await expect(prompt.getByRole("heading", { name: "Token and damage loop" })).toBeVisible();
  await expect(prompt.getByText("Pestermite", { exact: false })).toBeVisible();
  await expect(prompt.getByTestId("loop-entry-damage")).toHaveText("Each repeat deals 1 damage to seats B, C, D.");
  await expect(prompt.getByRole("button", { name: "Impact Tremors" })).toBeVisible();
});

test("shows newly created tokens one repeat at a time", async ({ page }) => {
  await page.clock.install();
  const fixture = await table(page);
  await fixture.publish(null);
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1000));
  fixture.showLoop(null, [], { id: "token-playback", selected: 2, completed: 2, reason: null,
    token_playback: { per_repeat: 1, refs: ["T1", "T2"] } });
  await fixture.publish(null, "active", [], [
    { id: "T1", n: "First token", t: "Token Creature" },
    { id: "T2", n: "Second token", t: "Token Creature" },
  ]);
  const board = page.locator(".boards-grid");
  await expect(board.locator('[data-card-ref="T1"]')).toHaveCount(0);
  await expect(board.locator('[data-card-ref="T2"]')).toHaveCount(0);
  await page.clock.runFor(100);
  await expect(board.locator('[data-card-ref="T1"]')).toBeVisible();
  await expect(board.locator('[data-card-ref="T2"]')).toHaveCount(0);
  await page.clock.runFor(100);
  await expect(board.locator('[data-card-ref="T2"]')).toBeVisible();
});

test("plays each resolved repeat on the battlefield before showing the result", async ({ page }) => {
  await page.clock.install();
  const fixture = await table(page);
  await fixture.publish(null);
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1000));
  fixture.showLoop(null, [], { id: "resolved-loop", selected: 12, completed: 12, reason: null,
    playback: [{ seat: "B", starting_life: 10, repeats: 4 }, { seat: "A", starting_life: 48, repeats: 8 }] });
  await fixture.publish(null, "complete");
  const playback = page.getByTestId("loop-playback");
  const opponentLife = page.locator('[data-player-ref="B"].life');
  await expect(playback).toContainText("0 / 12 repeats");
  await expect(opponentLife).toHaveAttribute("aria-label", "10 life");
  await expect(page.getByTestId("game-over-banner")).toHaveCount(0);
  await page.clock.runFor(100);
  await expect(playback).toContainText("1 / 12 repeats");
  await expect(opponentLife).toHaveAttribute("aria-label", "9 life");
  await page.clock.runFor(100);
  await expect(playback).toContainText("2 / 12 repeats");
  await expect(opponentLife).toHaveAttribute("aria-label", "8 life");
  await playback.getByRole("button", { name: "Skip to result" }).click();
  await expect(playback).toHaveCount(0);
  await expect(page.getByTestId("game-over-banner")).toBeVisible();
});

test("shows milled cards and zone counts one repeat at a time", async ({ page }) => {
  await page.clock.install();
  const fixture = await table(page);
  await fixture.publish(null);
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1000));
  const older = { id: "OLD", n: "Older card", t: "Creature" };
  const milled = Array.from({ length: 5 }, (_, index) => ({ id: `M${index + 1}`, n: `Milled card ${index + 1}`, t: "Land" }));
  fixture.showLoop(null, [], { id: "mill-playback", selected: 3, completed: 2, reason: "Changed trigger",
    life_playback: [{ seat: "B", starting_life: 34, delta: -2 }],
    mill_playback: { seat: "B", per_repeat: 2, starting_library: 8, starting_graveyard: 1, refs: milled.map((card) => card.id) } });
  await fixture.publish(null, "active", [], [], undefined, [], { lib_n: 3, gy: [older, ...milled] });

  const library = page.getByTestId("zone-B-library");
  const graveyard = page.getByTestId("zone-B-graveyard");
  await expect(library).toHaveAttribute("aria-label", "Library 8");
  await expect(graveyard).toHaveAttribute("aria-label", "Graveyard 1");
  await expect(graveyard).toContainText("Older card");
  await page.clock.runFor(100);
  await expect(page.getByTestId("loop-mill-counts")).toContainText("Library 6 · Graveyard 3");
  await expect(library).toHaveAttribute("aria-label", "Library 6");
  await expect(graveyard).toContainText("Milled card 2");
  await expect(page.locator('[data-player-ref="B"].life')).toHaveAttribute("aria-label", "32 life");
  await page.clock.runFor(100);
  await expect(library).toHaveAttribute("aria-label", "Library 4");
  await expect(graveyard).toContainText("Milled card 4");
  await page.getByRole("button", { name: "Skip to result" }).click();
  await expect(library).toHaveAttribute("aria-label", "Library 3");
  await expect(graveyard).toHaveAttribute("aria-label", "Graveyard 6");
  await expect(graveyard).toContainText("Milled card 5");
});

test("@browser-rules expanded choice Escape preserves a draft and inline Escape cancels it", async ({ page }) => {
  await page.setViewportSize({ width: 900, height: 520 });
  const fixture = await table(page);
  const action = {
    id: "activate-review", action: "activate", label: "Review fixture activation",
    form: { v: 1, fields: [{ name: "name", label: "Name", control: "text", required: true }], submit_label: "Confirm" },
  };
  await fixture.publish({
    id: "activation", kind: "priority", actor: "A", sim: 0, allow: ["pass", "activate"], cap: "cap:activation", ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }, action],
  });
  const opener = page.getByTestId("action-activate-review");
  await opener.click();
  const dock = page.getByTestId("adaptive-decision");
  const draft = page.getByTestId("choice-dialog");
  const input = draft.getByTestId("choice-name");
  await input.fill("Unsubmitted fixture name");
  if (await dock.getAttribute("data-decision-presentation") === "inline") {
    await draft.getByRole("button", { name: "Expand choice", exact: true }).click();
  }
  await expect(dock).toHaveAttribute("data-decision-presentation", "fullscreen");
  await input.focus();

  await page.keyboard.press("Escape");
  await expect(dock).toHaveAttribute("data-decision-presentation", "inline");
  await expect(input).toHaveValue("Unsubmitted fixture name");
  await expect(input).toBeFocused();
  expect(fixture.commands).toEqual([]);

  await page.keyboard.press("Escape");
  await expect(draft).toHaveCount(0);
  await expect(opener).toBeFocused();
  expect(fixture.commands).toEqual([]);

  await opener.click();
  await expect(input).toHaveValue("");
  await expect(draft.getByRole("button", { name: "Cancel", exact: true })).toBeFocused();
  await page.keyboard.press("Escape");
  await expect(draft).toHaveCount(0);
  await expect(opener).toBeFocused();

  await opener.click();
  const cancel = draft.getByRole("button", { name: "Cancel", exact: true });
  await cancel.click();
  await expect(opener).toBeFocused();

  await opener.click();
  await expect(cancel).toBeFocused();
  const menu = page.getByTestId("open-game-menu");
  await page.evaluate(() => {
    window.addEventListener("keydown", () => {
      requestAnimationFrame(() => document.querySelector<HTMLElement>('[data-testid="open-game-menu"]')?.focus());
    }, { capture: true, once: true });
  });
  await page.keyboard.press("Escape");
  await expect(draft).toHaveCount(0);
  await expect(menu).toBeFocused();
  expect(fixture.commands).toEqual([]);
});

test("@browser-rules search controls stay reachable above a scrollable result list on short screens", async ({ page }) => {
  await page.setViewportSize({ width: 900, height: 520 });
  const fixture = await table(page);
  const cards = Array.from({ length: 24 }, (_, index) => ({ id: `choice-${index + 1}`, n: `Fixture land ${index + 1}`, t: "Land" }));
  const search = modal("short-search", [{
    name: "search_cards", label: "Search results", control: "refs", minimum: 0, maximum: 1,
    options: cards.map(({ id, n }) => ({ label: n, value: id })),
  }], "search_library");
  search.kind = "semantic.search";
  search.ctx = { ...search.ctx, preview_cards: cards, presentation: { title: "Find a fixture land", accept: "Put onto battlefield" } };
  await fixture.publish(search);
  const dock = page.getByTestId("adaptive-decision");
  const form = page.getByRole("form", { name: "Find a fixture land" });
  const toggle = form.getByRole("button", { name: /^(Expand choice|Return to table)$/ });
  if (await dock.getAttribute("data-decision-presentation") === "inline") await toggle.click();
  await expect(dock).toHaveAttribute("data-decision-presentation", "fullscreen");
  for (const viewport of [{ width: 900, height: 520 }, { width: 740, height: 432 }, { width: 420, height: 440 }]) {
    await page.setViewportSize(viewport);
    const confirm = form.getByTestId("submit-choice");
    for (const control of [confirm, toggle, form.getByRole("button", { name: "Minimize choice" })]) {
      await expect(control).toBeInViewport({ ratio: 1, timeout: 2500 });
      await expect.poll(() => control.evaluate((button) => {
        const box = button.getBoundingClientRect();
        return button.contains(document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2));
      })).toBe(true);
    }
  }

  await form.getByRole("button", { name: "Return to table" }).click();
  await expect(dock).toHaveAttribute("data-decision-presentation", "inline");
  await expect(form.getByTestId("submit-choice")).toBeInViewport({ ratio: 1, timeout: 2500 });
  await form.getByRole("button", { name: "Expand choice" }).click();
  await expect(dock).toHaveAttribute("data-decision-presentation", "fullscreen");
  const fields = await form.locator(".contextual-fields").boundingBox();
  const footer = await form.locator("footer").boundingBox();
  expect(fields!.y + fields!.height).toBeLessThanOrEqual(footer!.y + 1);

  await page.setViewportSize({ width: 1920, height: 1080 });
  const results = form.getByRole("group", { name: "Search results", exact: true });
  await expect.poll(() => results.locator(".card-choice-button").evaluateAll((tiles) =>
    new Set(tiles.map((tile) => Math.round(tile.getBoundingClientRect().top))).size)).toBeGreaterThanOrEqual(2);

  await form.getByRole("searchbox", { name: "Filter cards by name" }).fill("Fixture land 24");
  const last = form.getByRole("button", { name: "Fixture land 24", exact: true });
  await last.click();
  await expect(last).toHaveAttribute("aria-pressed", "true");
  await form.getByRole("button", { name: "Put onto battlefield", exact: true }).click();
  await expect.poll(() => fixture.commands.map((command) => command.choices)).toEqual([{ search_cards: ["choice-24"] }]);
});
