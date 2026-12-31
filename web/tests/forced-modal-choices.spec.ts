import { figures, roster } from "../src/tabletop/motion/figureCatalog.ts";
import { createHash } from "node:crypto";
import { canonicalizeState } from "./support/tableAuth.ts";
import { chromium, expect, test, type Locator, type Page, type Route, type WebSocketRoute } from "@playwright/test";
import type { DetectedLoop, GameLifecycle, LoopResponse, RewindProposalState, Room } from "../src/api.ts";
import type { CommandEnvelope, Decision, JsonValue, LegalAction } from "../src/generated/protocol.ts";
import type { EmptyPriorityHolds } from "../src/tableAutomation.ts";
import type { PriorityPolicyEdit, PriorityPolicySnapshot } from "../src/table/session/priorityHoldPolicy.ts";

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

async function existingGameStops(page: Page, value: Record<string, JsonValue>) {
  await page.addInitScript(({key, value}) => sessionStorage.setItem(key, JSON.stringify(value)),
    {key: "np:priority:v1:" + guestId + ":" + gameId, value});
}

// Exercise the real WebGL card renderer and interactions without scheduling
// unrelated terrain animations on every software-rendered input frame.
async function quietTable(page: Page) {
  await page.addInitScript(id => {
    const key = "np:tabletop:v1:" + id;
    if (localStorage.getItem(key) === null) localStorage.setItem(key, JSON.stringify({ environment: "quiet" }));
  }, guestId);
}

async function table(page: Page, preferences: Record<string, JsonValue> = {}, activeSeat = "A", entry = "/", canUseKeeper = false) {
  let stream: WebSocketRoute | undefined;
  let campaign = false;
  let tokenArt: Record<string, string> | undefined;
  let revision = 0;
  let winner: string | null = null;
  let result: { draw?: boolean; observer?: boolean; multiplayer?: boolean } = {};
  let turnSequence = 1;
  let prioritySeat = "A";
  let lastView: string | undefined;
  let motionEvents: { events: Record<string, JsonValue>[]; delta: boolean } | undefined;
  let status: GameLifecycle["status"] = "active";
  let phase = "precombat_main";
  let step = "main";
  let fastEmptyPriority = false;
  let definitions: Record<string, JsonValue>[] = [];
  let localZones: Record<string, JsonValue> = {};
  let additionalBoards: Partial<Record<"C" | "D", Record<string, JsonValue>>> = {};
  let combatState: Record<string, JsonValue> | undefined;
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
    game_id: gameId, room_id: roomId, format_profile: result.multiplayer ? "commander_multiplayer" : "commander_duel", status, state_revision: revision,
    ...(campaign ? { campaign: true } : {}),
    loop_version: loopVersion, loop_holds: loopHolds, loop_result: loopResult,
    loop_pending: currentLoop !== null && currentLoop.stage !== "finished",
    seat: result.observer ? null : "A", spectator: !!result.observer, role: result.observer ? "spectator" : "player",
    owner: true, can_stop: true, can_resume: false, rewind,
    created_at: "2026-11-28T12:00:00Z", updated_at: "2026-11-28T12:00:00Z", turn_sequence: turnSequence,
    active_player: activeSeat, phase, step, pending_principals: ["pilot:A"],
    winner, game_over: status === "complete", draw: !!result.draw,
    pause_reason: rewindPause ? { kind: "administrative_stop", label: "A rewind vote is open" } : null,
    commands: commands.length, decisions: 0, events: 0,
    persistence: { pending: false, pending_seconds: null, last_total_seconds: null,
      last_authoritative_seconds: null, last_derived_review_seconds: null },
  });
  await page.addInitScript((id) => sessionStorage.setItem("commander-room", id), roomId);
  await page.route("**/api/v1/**", async (route) => {
    switch (new URL(route.request().url()).pathname) {
      case "/api/v1/system": return route.fulfill({ json: { card_data: { ready: true } } });
      case "/api/v1/me": return route.fulfill({ json: { guest: { guest_id: guestId, display_name: "Fixture player", can_use_keeper: canUseKeeper, expires_at: "2099-01-01" } } });
      case "/api/v1/me/table-preferences": return route.fulfill({ json: { guest_id: guestId, preferences, colors: null } });
      case "/api/v1/rooms/" + roomId: return route.fulfill({ json: { room } });
      case "/api/v1/games/" + gameId: return route.fulfill({ json: { game: lifecycle() } });
      case "/api/v1/games/" + gameId + "/priority-holds": {
        if (route.request().method() === "GET") return route.fulfill({ status: 404 });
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
  await page.goto(entry);
  await expect.poll(() => Boolean(stream)).toBe(true);
  return {
    commands,
    decisionTimings,
    loopResponses,
    rewindVotes,
    talkMessages,
    priorityHolds,
    bugReports,
    async reloadAndWaitForStream() {
      stream = undefined;
      await page.reload();
      await expect.poll(() => Boolean(stream)).toBe(true);
    },
    setTokenArt(keys: Record<string, string>) { tokenArt = keys; },
    setCampaign(value: boolean) { campaign = value; },
    setDefinitions(next: Record<string, JsonValue>[]) {
      definitions = next;
    },
    showMotionEvents(events: Record<string, JsonValue>[], delta = true) {
      motionEvents = { events, delta };
    },
    setWinner(seat: string | null, outcome: typeof result = {}) {
      winner = seat;
      result = outcome;
      if (outcome.observer) watching = true;
    },
    watchAsConceded(value: boolean) {
      watching = value;
    },
    setOpponentEliminated(value: boolean) {
      opponentEliminated = value;
    },
    showTurn(seat: string, nextPhase: string, nextStep: string, nextTurn = turnSequence) {
      turnSequence = nextTurn;
      activeSeat = seat;
      phase = nextPhase;
      step = nextStep;
    },
    showPriority(seat: string) {
      prioritySeat = seat;
    },
    enableFastEmptyPriority() {
      fastEmptyPriority = true;
    },
    async reconnect() {
      const old = stream!;
      await old.close({ code: 1012, reason: "Reconnecting the fixture" });
      await expect.poll(() => Boolean(stream && stream !== old)).toBe(true);
    },
    setLocalZones(zones: Record<string, JsonValue>) {
      localZones = zones;
    },
    setAdditionalBoards(boards: typeof additionalBoards) {
      additionalBoards = boards;
    },
    showCombat(combat: Record<string, JsonValue>) {
      combatState = combat;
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
    pauseBeforeRewindArrives(proposal: RewindProposalState, canPropose = true) {
      status = "paused";
      rewindPause = true;
      stream!.send(JSON.stringify({ type: "lifecycle", game: { ...lifecycle(), seat: null, rewind: undefined, can_rewind: canPropose } }));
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
      opponentZones?: { life?: number; lib_n: number; gy: Record<string, JsonValue>[]; ex?: Record<string, JsonValue>[];
        known_hand?: Record<string, JsonValue>[]; counters?: Record<string, number> }, waitForView = true,
      explanations?: Record<string, JsonValue>) {
      status = nextStatus;
      revision++;
      const state = { game: { id: gameId }, ...(explanations ? { action_explanations: explanations } : {}), players: {
        A: { life: 40, in: watching ? 0 : 1, bf: battlefield, ...localZones, ...(watching ? {} : { hand }) },
        B: { life: 40, in: opponentEliminated ? 0 : 1, bf: opponentBattlefield ?? [], ...opponentZones },
        ...(opponentBattlefield ? { C: { life: 40, in: 1 }, D: { life: 40, in: 1 } } : {}),
        ...additionalBoards,
      }, stack, ...(combatState ? { combat: combatState } : {}), turn: { active: activeSeat, phase, priority: prioritySeat, seq: turnSequence, step,
        ...(fastEmptyPriority ? { fast_empty_priority: true } : {}) } };
      const canonical = canonicalizeState(state);
      const hash = createHash("sha256").update(canonical).digest("hex").slice(0, 20);
      const delta = Boolean(motionEvents?.delta && lastView);
      stream!.send(JSON.stringify({ type: "projection", game: lifecycle(), token_art: tokenArt, packet: {
        v: "3.0", mode: delta ? "delta" : "full", principal: watching ? "spectator" : "pilot:A",
        base: delta ? lastView : null, view_revision: revision, pkt: revision,
        view: hash, decision, defs: definitions, events: motionEvents?.events,
        ...(delta ? { patch: [{ op: "replace", path: "", value: state }] } : { state }),
      } }));
      lastView = hash;
      motionEvents = undefined;
      if (waitForView) await expect(page.locator(".game-shell").first()).toHaveAttribute("data-view-revision", String(revision));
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

test("@browser-lifecycle @T24 navigates battlefield lanes, wells and pages on the keyboard", async ({ page }) => {
  await quietTable(page);
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  const creatures = Array.from({ length: 4 }, (_, index) => ({
    id: "A" + (index + 10), n: "Trial creature " + (index + 1), t: "Creature", p: 2, q: 2,
  }));
  const land = { id: "A90", n: "Trial land", t: "Land" };
  await fixture.publish(null, "active", [], [...creatures, land]);
  const field = page.getByTestId("meridian-field");
  const cards = field.getByRole("button", { name: /^Inspect Trial creature/ });
  await expect(cards).toHaveCount(4);
  expect(await cards.evaluateAll(nodes => nodes.map(node => (node as HTMLElement).tabIndex))).toEqual([0, -1, -1, -1]);

  const first = cards.first();
  await first.focus();
  await page.keyboard.press("ArrowRight");
  await expect(cards.nth(1)).toBeFocused();
  await page.keyboard.press("End");
  await expect(cards.last()).toBeFocused();
  await page.keyboard.press("Home");
  await expect(first).toBeFocused();
  await page.keyboard.press("ArrowDown");
  await expect(field.getByRole("button", { name: "Inspect Trial land", exact: true })).toBeFocused();
  await first.focus();
  await page.keyboard.press("Tab");
  expect(await cards.evaluateAll(nodes => nodes.includes(document.activeElement!))).toBe(false);

  const exile = field.getByTestId("zone-A-exile");
  const graveyard = field.getByTestId("zone-A-graveyard");
  const command = field.getByTestId("zone-A-command");
  await expect(exile).toHaveAttribute("tabindex", "0");
  await expect(command).toHaveAttribute("tabindex", "-1");
  await exile.focus();
  await page.keyboard.press("End");
  await expect(graveyard).toBeFocused();
  await page.keyboard.press("Home");
  await expect(exile).toBeFocused();

  const seats = field.locator("button[data-seat-target]");
  await expect(seats).toHaveCount(2);
  expect(await seats.evaluateAll(nodes => nodes.map(node => (node as HTMLElement).tabIndex))).toEqual([0, -1]);
  await seats.first().focus();
  await page.keyboard.press("End");
  await expect(seats.last()).toBeFocused();
  await page.keyboard.press("Home");
  await expect(seats.first()).toBeFocused();

  await cards.nth(1).focus();
  await fixture.publish(null, "active", [], [creatures[0], ...creatures.slice(2), land]);
  await expect(field.getByRole("button", { name: /^Inspect Trial creature 1/ })).toBeFocused();

  const crowded = Array.from({ length: 60 }, (_, index) => ({
    id: "A" + (index + 100), n: "Crowded creature " + (index + 1), t: "Creature", p: 1, q: 1,
  }));
  await fixture.publish(null, "active", [], crowded);
  const visibleCards = field.getByRole("button", { name: /^Inspect Crowded creature/ });
  const more = field.getByRole("button", { name: "Next Creatures page" });
  await expect(more).toBeEnabled();
  const firstPageRef = await visibleCards.first().getAttribute("data-card-ref");
  await visibleCards.first().focus();
  await page.keyboard.press("PageDown");
  await expect(visibleCards.first()).not.toHaveAttribute("data-card-ref", firstPageRef!);
  await expect(visibleCards.first()).toBeFocused();
  await page.keyboard.press("PageUp");
  await expect(visibleCards.first()).toHaveAttribute("data-card-ref", firstPageRef!);
  await expect(visibleCards.first()).toBeFocused();
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T24 keeps the selected menu section through the opening disclosure event", async ({ page }) => {
  const fixture = await table(page, {}, "A", "/tabletop");
  await fixture.publish(null, "active");
  const menu = page.locator("details.game-menu");
  await menu.evaluate(async (disclosure: HTMLDetailsElement) => {
    const toggled = new Promise<void>(resolve => disclosure.addEventListener("toggle", () => resolve(), { once: true }));
    disclosure.querySelector<HTMLElement>('[data-testid="open-game-menu"]')!.click();
    [...disclosure.querySelectorAll<HTMLButtonElement>(".game-menu-tabs button")]
      .find(button => button.textContent === "Table settings")!.click();
    await toggled;
    await new Promise(requestAnimationFrame);
  });
  const settingsTab = menu.getByRole("button", { name: "Table settings", exact: true });
  const settings = menu.getByTestId("table-settings");
  await expect(settingsTab).toHaveAttribute("aria-pressed", "true");
  await settings.locator(":scope > summary").press("Space");
  await expect(settings).toHaveAttribute("open", "");
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T24 requires a fresh Enter before the next decision can commit", async ({ page }) => {
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const choice = (id: string) => modal(id, [{
    name: "amount", label: "Amount", control: "integer", minimum: 1, maximum: 3, required: true,
  }], "keyboard_test");
  await fixture.publish(choice("first-keyboard-choice"));
  const panel = page.getByTestId("decision-panel");
  const confirm = panel.getByTestId("submit-choice");
  await confirm.focus();
  await page.keyboard.down("Enter");
  await expect.poll(() => fixture.commands.map(command => command.decision_id)).toEqual(["first-keyboard-choice"]);
  await fixture.publish(choice("second-keyboard-choice"));
  await confirm.focus();
  await page.keyboard.down("Enter");
  await page.keyboard.up("Enter");
  expect(fixture.commands.map(command => command.decision_id)).toEqual(["first-keyboard-choice"]);
  await confirm.press("Enter");
  await expect.poll(() => fixture.commands.map(command => command.decision_id)).toEqual(["first-keyboard-choice", "second-keyboard-choice"]);
});

test("@browser-lifecycle @T24 skips to named table areas and separates text entry from confirmation", async ({ page }) => {
  await quietTable(page);
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const name = modal("keyboard-name", [{ name: "name", label: "Card name", control: "text", required: true }], "name_card");
  const hand = [{ id: "A3", n: "Island", t: "Basic Land — Island" }];
  await fixture.publish(null, "active", [], [], undefined, hand);
  const shell = page.locator(".game-shell");
  await expect(page.getByTestId("meridian-field")).toBeVisible();
  await expect(page.getByTestId("tabletop-hand")).toBeVisible();
  const match = await page.evaluate(() => location.hash);
  await shell.getByRole("link", { name: "Skip to battlefield", exact: true }).press("Enter");
  await expect(page.getByTestId("meridian-field")).toBeFocused();
  await shell.getByRole("link", { name: "Skip to hand", exact: true }).press("Enter");
  await expect(page.getByTestId("tabletop-hand")).toBeFocused();
  await shell.getByRole("link", { name: "Skip to activity", exact: true }).press("Enter");
  await expect(page.locator("#meridian-stack-activity")).toBeFocused();
  await shell.getByRole("link", { name: "Skip to game menu", exact: true }).press("Enter");
  await expect(page.getByTestId("open-game-menu")).toBeFocused();
  await fixture.publish(name, "active", [], [], undefined, hand);
  await shell.getByRole("link", { name: "Skip to activity", exact: true }).press("Enter");
  const log = page.getByTestId("public-game-log");
  await expect(log).toBeVisible();
  await log.getByRole("button", { name: "Back to table" }).press("Escape");
  await expect(log).toHaveCount(0);
  await shell.getByRole("link", { name: "Skip to current actions", exact: true }).press("Enter");
  const tray = page.getByTestId("decision-panel");
  await expect(tray).toBeFocused();
  expect(await page.evaluate(() => location.hash)).toBe(match);

  await page.route("**/api/v1/me/card-names", route => route.fulfill({ json: { names: ["Sol Ring"] } }));
  const input = tray.getByRole("combobox", { name: "Card name" });
  await input.fill("Sol");
  await expect(tray.getByRole("option", {name:"Sol Ring",exact:true})).toHaveCount(1);
  expect(fixture.commands).toHaveLength(0);
  await input.fill("Island");
  await input.evaluate((element: HTMLInputElement) => {
    element.dispatchEvent(new KeyboardEvent("keydown", { key: "Enter", code: "Enter", isComposing: true, bubbles: true, cancelable: true }));
    element.form!.requestSubmit();
    element.dispatchEvent(new KeyboardEvent("keyup", { key: "Enter", code: "Enter", bubbles: true }));
  });
  await input.press("Enter");
  expect(fixture.commands).toHaveLength(0);
  await tray.getByTestId("submit-choice").press("Enter");
  await expect.poll(() => fixture.commands.length).toBe(1);
  expect(fixture.commands[0].choices).toEqual({ name: "Island" });
});

test("@browser-lifecycle @T35 Meridian deals readable hands before enabling Keep, including redraws", async ({ page }) => {
  await page.setViewportSize({width:1366, height:768});
  const fixture = await table(page, {autoPass:false}, "A", "/tabletop");
  fixture.showTurn("A", "setup", "mulligan", 0);
  fixture.showPriority("");
  const ask = (id:string): Decision => ({
    id, kind:"mulligan.declare", actor:"A", sim:0, allow:["keep","mulligan"], cap:"cap:"+id, ctx:{},
    legal_actions:[{id:"keep",action:"keep"}, {id:"mulligan",action:"mulligan"}],
  });
  // Confirm from actual button state before the first card image arrives.
  await page.evaluate(() => {
    const log: string[] = [];
    (window as Window & { openingLog?: string[] }).openingLog = log;
    const observer = new MutationObserver(() => {
      const keep = document.querySelector<HTMLButtonElement>("[data-testid=action-keep]");
      if (!keep) return;
      const state = [keep.disabled ? "waiting" : "ready",
        document.querySelectorAll("#meridian-hand [data-fan-entry]").length].join("/");
      if (log.at(-1)!==state) log.push(state);
    });
    observer.observe(document.body, {childList:true, subtree:true, attributes:true, attributeFilter:["disabled"]});
  });
  let release!: () => void;
  const delayed = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/api/v1/cards/**", async route => {
    await delayed;
    await route.fulfill({contentType:"image/svg+xml",
      body:'<svg xmlns="http://www.w3.org/2000/svg" width="488" height="680"><rect width="488" height="680" fill="teal"/></svg>'});
  });
  const cards = [{id:"A17", cid:"a0000017", n:"Forest", t:"Basic Land"}];
  const keep = page.getByTestId("action-keep");
  await fixture.publish(ask("deal-1"),"active",[],[],[],cards);
  await expect(page.locator("[data-seat=A] [data-choosing-hand]")).toHaveText("Choosing hand");
  await expect(page.locator("[data-seat=B] [data-choosing-hand]")).toHaveCount(0);
  await expect(keep).toBeDisabled();
  await expect(page.getByTestId("action-mulligan")).toBeDisabled();
  release();
  await expect(keep).toBeEnabled();
  await page.getByRole("button",{name:"Collapse hand",exact:true}).click();
  await expect(keep).toHaveCount(0);
  await page.getByRole("button",{name:"Review hand",exact:true}).click();
  await expect(page.locator("#meridian-hand [data-fan-entry=A17]")).toBeVisible();
  await expect(keep).toBeEnabled();
  await fixture.publish(ask("deal-2"),"active",[],[],[],[{id:"A18",n:"Forest",t:"Basic Land"}]);
  await expect(page.locator("#meridian-hand [data-fan-entry=A18]")).toContainText("Forest");
  await expect(keep).toBeEnabled();
  const result = await page.evaluate(() => (window as Window & { openingLog?: string[] }).openingLog);
  expect(result).not.toContain("ready/0");
  fixture.showTurn("A","beginning","upkeep",1);
  await fixture.publish(null);
  await expect(page.locator("[data-choosing-hand]")).toHaveCount(0);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T14 Meridian keeps the modeled table when the grain worker cannot start", async ({ page }) => {
  await page.addInitScript(() => {
    const Native = window.Worker;
    window.Worker = class extends Native {
      constructor(url: string | URL, options?: WorkerOptions) {
        if (String(url).includes("environment.worker")) throw new Error("Surface worker unavailable");
        super(url, options);
      }
    };
  });
  await page.emulateMedia({ reducedMotion:"reduce" });
  const fixture=await table(page,{autoPass:false},"A","/tabletop");
  await fixture.publish(null,"active",[],[],[]);
  const field=page.getByTestId("meridian-field");
  const canvas=field.locator("[data-field-paint] canvas").first();
  await expect(canvas).toHaveAttribute("data-surface-model","relief",{timeout:25000});
  await expect(canvas).toHaveAttribute("data-grain","base");
  await expect(field).toHaveAttribute("data-field-renderer","webgl");
  await page.setViewportSize({width:1280,height:800});
  await expect(canvas).toHaveAttribute("data-environment",/.+/);
  expect(fixture.commands).toHaveLength(0);
});

test("Meridian stacks Keep this hand above the secondary mulligan action", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  await fixture.publish({
    id: "opening-hand", kind: "mulligan.declare", actor: "A", sim: 0, allow: ["keep", "mulligan"],
    cap: "cap:opening-hand", ctx: { bottom_on_keep: 0, if_mulligan: { draw: 7, bottom: 1 } },
    legal_actions: [{ id: "keep", action: "keep" }, { id: "mulligan", action: "mulligan" }],
  });

  const controls = page.getByRole("group", { name: "Opening hand actions" });
  const keep = controls.getByRole("button", { name: "Keep this hand" });
  const mulligan = controls.getByRole("button", { name: "Mulligan to 6" });
  await expect(controls.getByRole("button")).toHaveCount(2);
  await expect(page.getByText("Redraw 7. Put 1 on the bottom if you keep the new hand.")).toBeVisible();
  await expect(keep).toHaveCSS("background-color", "rgb(237, 200, 139)");
  await expect(mulligan).toHaveCSS("background-color", "rgb(26, 46, 59)");
  await expect(mulligan).toBeInViewport({ ratio: 1 });
  const first = (await keep.boundingBox())!;
  const second = (await mulligan.boundingBox())!;
  expect(first.y + first.height).toBeLessThanOrEqual(second.y);
  expect(first.x).toBe(second.x);
  expect(first.width).toBe(second.width);
  await keep.focus();
  await page.keyboard.press("Tab");
  await expect(mulligan).toBeFocused();
  await page.keyboard.press("Enter");
  await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["mulligan"]);
});

test("Meridian selects mulligan bottoms and cleanup discards directly in the hand", async ({ page }) => {
  const fixture = await table(page, {}, "A", "/tabletop");
  await page.setViewportSize({ width: 1366, height: 768 });
  const hand = Array.from({ length: 7 }, (_, i) => ({ id: "A" + i, n: "Card " + i, t: "Instant" }));
  const publish = (kind: string, action: string) => fixture.publish({
    id: kind, kind, actor: "A", sim: 0, allow: [action], cap: "cap:" + kind, ctx: { count: 2 },
    legal_actions: [{ id: action, action, form: { v: 1, submit_label: "Confirm", fields: [{
      control: "refs", name: "cards", label: "Cards", minimum: 2, maximum: 2, required: true,
      options: hand.map(({ id, n }) => ({ value: id, label: n })),
    }] } }],
  }, "active", [], [], [], hand);
  const card = (id: string) => page.locator(`[data-fan-entry="${id}"]`);
  const dock = page.locator("[data-meridian-hand-choice]");
  const confirm = dock.getByTestId("submit-choice");
  for (const [i, kind, action] of [[0, "mulligan.bottom", "bottom"], [1, "cleanup.discard", "discard"]] as const) {
    if (i) await page.setViewportSize({ width: 890, height: 520 });
    await publish(kind, action);
    await expect(dock).toBeVisible();
    await expect(page.locator("dialog:modal")).toHaveCount(0);
    await expect(dock).toContainText("0/2");
    await expect(confirm).toBeDisabled();
    await card("A0").click();
    await expect(card("A0")).toHaveAttribute("aria-pressed", "true");
    await expect(confirm).toBeDisabled();
    await card("A0").press("Enter");
    await expect(dock).toContainText("0/2");
    await card("A6").press("Enter");
    await card("A1").press("Enter");
    await expect(card("A6")).toHaveAttribute("data-hand-choice", "1");
    await expect(card("A1")).toHaveAttribute("data-hand-choice", "2");
    await expect(dock).toContainText("2/2");
    await expect(confirm).toBeInViewport({ ratio: 1 });
    expect(fixture.commands).toHaveLength(i);
    await confirm.click();
    await expect.poll(() => fixture.commands[i]?.choices).toEqual({ cards: ["A6", "A1"] });
  }
});

for (const [accept, operation, labelText] of [
  ["put", "offer_optional_counter_placement", "Deathbringer Thoctar — Whenever another creature dies, you may put a +1/+1 counter on this creature."],
  ["apply", "offer_optional_effect", "Pawn of Ulamog — Whenever another nontoken creature you control dies, you may create a token."],
]) for (const answer of [accept, "decline"]) test("remembers only the matching trigger · " + operation + " · " + answer, async ({page}) => {
  const fixture = await table(page, { autoPass:true }, "A", "/tabletop");
  const ask = (id: string, label = labelText) => {
    const stack = {id:"S"+id,kind:"triggered_ability",cid:"db790afb",ctl:"A",label};
    return fixture.publish({...modal(id,[{name:"choice",control:"select",required:true,
      options:[{value:accept,label:accept === "put" ? "Put" : "Apply"},{value:"decline",label:"Decline"}]}], operation),
      ctx:{operation,stack:stack.id,prompt:accept === "put" ? "Put the counters?" : "Apply the optional effect?"}}, "active", [stack]);
  };
  await ask("1");
  const panel = page.getByTestId("contextual-decision");
  if (accept === "put") await expect(panel).toContainText("Put a +1/+1 counter on Deathbringer Thoctar?");
  await expect.poll(async () => (await panel.boundingBox())?.height ?? Infinity).toBeLessThan(400);
  await panel.getByRole("checkbox",{name:/Remember for this ability/}).check();
  await panel.getByTestId("decision-"+answer).click();
  await expect.poll(()=>fixture.commands.length).toBe(1);
  await ask("2");
  await expect.poll(()=>fixture.commands.map(c=>c.choices.choice)).toEqual([answer,answer]);
  await ask("3","A different counter placement");
  await expect(panel.getByRole("checkbox")).not.toBeChecked();
  expect(fixture.commands.length).toBe(2);
});

test("auto-orders each equivalent attack trigger only when every occurrence is certified", async ({ page }) => {
  const fixture = await table(page, { autoPass: true });
  const refs = Array.from({ length: 6 }, (_, i) => "S" + (i + 10));
  async function offer(id: string, hint?: string[]) {
    const rows = refs.map(value => ({ id: value, label: "Raid Bombardment" }));
    const order = {
      ...modal(id, [{ name: "triggers", control: "refs", required: true, ordered: true,
        minimum: 6, maximum: 6, options: rows.map(row => ({value: row.id, label: row.label})), default: refs }], ""),
      kind: "trigger.order", allow: ["order"], ctx: { triggers: rows, equivalent_order: hint,
        preview_cards: rows.map(row => ({id: row.id, n: row.label, cid: "00000001"})) },
    };
    order.legal_actions[0] = { ...order.legal_actions[0], id: "order", action: "order" };
    await fixture.publish(order);
  }
  await offer("identical", refs);
  await expect.poll(() => fixture.commands.map(move => move.choices.triggers)).toEqual([refs]);
  await fixture.publish(null);
  await offer("identical", refs);
  await offer("different-defenders");
  await expect(page.getByTestId("submit-choice")).toBeVisible();
  await offer("duplicate-occurrence", [...refs.slice(1), refs[5]]);
  await expect(page.getByTestId("submit-choice")).toBeVisible();
  await offer("not-an-option", [...refs.slice(1), "S999"]);
  await expect(page.getByTestId("submit-choice")).toBeVisible();
  expect(fixture.commands).toHaveLength(1);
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

test("@browser-lifecycle @T31 keeps the portrait reachable in narrow card review", async ({ page }) => {
  await page.setViewportSize({ width: 680, height: 760 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const island = { cid: "00000017", n: "Island", t: "Basic Land — Island", o: "{T}: Add {U}." };
  await page.route("**/api/v1/cards/00000017/image?**", route => route.fulfill({
    contentType: "image/svg+xml",
    body: '<svg xmlns="http://www.w3.org/2000/svg" width="488" height="680"><rect width="488" height="680" fill="#153c65"/></svg>',
  }));
  fixture.setDefinitions([island]);
  const lands = Array.from({ length: 16 }, (_, index) => ({ ...island, id: "A" + (index + 17), tap: 1 }));
  const choice = modal("compact-card-review", [{
    name: "objects", control: "refs", label: "Lands to untap", minimum: 0, maximum: 3,
    options: lands.map(({ id, n }) => ({ value: id, label: n })),
  }], "choose_untap_lands");
  await fixture.publish(choice, "active", [], lands);
  await page.getByTestId("adaptive-decision").getByRole("button", { name: "Review cards", exact: true }).press("Enter");
  const review = page.locator("dialog:modal").filter({ hasText: "Back to choices" });
  const cards = review.getByRole("tab", { name: "Cards", exact: true });
  const preview = review.getByRole("tab", { name: "Preview", exact: true });
  await expect(cards).toHaveAttribute("aria-selected", "true");
  const candidate = review.getByTestId("choice-objects-A28");
  await candidate.scrollIntoViewIfNeeded();
  await candidate.press("Space");
  await expect(review.getByLabel("Selected cards")).toContainText("Island · Copy 12");
  const scroller = review.locator(".contextual-fields");
  const cardsScroll = await scroller.evaluate(node => node.scrollTop);
  expect(cardsScroll).toBeGreaterThan(0);
  await cards.press("ArrowRight");
  await expect(preview).toBeFocused();
  await expect(preview).toHaveAttribute("aria-selected", "true");
  await expect(candidate).toBeHidden();
  const details = review.getByRole("tabpanel", { name: "Preview", exact: true });
  const art = details.locator(".inspector-art img");
  await expect(art).toBeVisible();
  await expect(art).toHaveCSS("object-fit", "contain");
  await expect(details.getByLabel("Oracle text").getByRole("img", { name: "blue mana" })).toBeVisible();
  await expect(review.getByLabel("Selected cards")).toContainText("Island · Copy 12");
  await expect(review.getByTestId("submit-choice")).toBeInViewport();
  await page.keyboard.press("Tab");
  await expect(details).toBeFocused();
  await preview.press("ArrowLeft");
  await expect(cards).toBeFocused();
  await expect.poll(async () => Math.abs(await scroller.evaluate(node => node.scrollTop) - cardsScroll)).toBeLessThanOrEqual(1);
  await cards.press("End");

  await page.setViewportSize({ width: 1366, height: 768 });
  await expect(preview).toHaveCount(0);
  await expect(candidate).toHaveAttribute("aria-pressed", "true");
  await expect(review.getByRole("region", { name: "Card preview" })).toBeFocused();
  await page.setViewportSize({ width: 680, height: 760 });
  await expect(preview).toHaveAttribute("aria-selected", "true");
  await preview.press("Home");
  await expect(cards).toBeFocused();
  await expect(candidate).toBeVisible();
  await expect(candidate).toHaveAttribute("aria-pressed", "true");
  expect(fixture.commands).toHaveLength(0);
  await review.getByTestId("submit-choice").press("Enter");
  await expect.poll(() => fixture.commands.map(command => command.choices)).toEqual([{ objects: ["A28"] }]);
});

for (const viewport of [{ width: 1366, height: 768 }, { width: 1920, height: 1080 }]) {
  test(`@browser-lifecycle @T31 follows card columns when a choice is unavailable at ${viewport.width}`, async ({ page }) => {
    await page.setViewportSize(viewport);
    const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
    const dualLand = { cid: "00000018", n: "Barkchannel Pathway", t: "Land", face: 0, o: "{T}: Add {G}." };
    fixture.setDefinitions([{ ...dualLand, faces: [
      { n: "Barkchannel Pathway", t: "Land", o: "{T}: Add {G}." },
      { n: "Tidechannel Pathway", t: "Land", o: "{T}: Add {U}." },
    ] }]);
    const lands = Array.from({ length: 20 }, (_, index) => ({
      ...(index === 1 ? dualLand : { n: "Island", t: "Basic Land — Island" }),
      id: "A" + (index + 17), tap: 1,
    }));
    const untap = (revoked = ["A17"]) => modal("spatial-card-review", [{
      name: "objects", control: "refs", label: "Lands to untap", minimum: 0, maximum: 3,
      options: lands.map(({ id, n }) => ({
        value: id, label: n, ...(revoked.includes(id) ? { available: false } : {}),
      })),
    }], "choose_untap_lands");
    await fixture.publish(untap(), "active", [], lands);
    const surface = page.getByTestId("adaptive-decision");
    await surface.getByRole("button", { name: "Review cards" }).press("Enter");
    const review = page.locator("dialog:modal").filter({ hasText: "Back to choices" });
    await expect(review).toBeVisible();

    const tiles = review.locator(".card-choice-button");
    await expect(tiles).toHaveCount(lands.length);
    await expect(tiles.first()).toBeDisabled();
    const column = await tiles.evaluateAll(buttons => {
      const origin = buttons[1] as HTMLButtonElement;
      const nextRow = buttons.find(node => (node as HTMLElement).offsetTop > origin.offsetTop) as HTMLElement;
      if (origin.offsetTop !== (buttons[0] as HTMLElement).offsetTop || !nextRow) return null;
      const below = buttons.find(node => (node as HTMLElement).offsetTop === nextRow.offsetTop
        && (node as HTMLElement).offsetLeft === origin.offsetLeft);
      return { origin: origin.dataset.testid!, below: below?.getAttribute("data-testid") };
    });
    expect(column?.below).toBeTruthy();
    const origin = review.getByTestId(column!.origin);
    const below = review.getByTestId(column!.below!);
    await origin.press("ArrowDown");
    await expect(below).toBeFocused();
    await page.keyboard.press("ArrowUp");
    await expect(origin).toBeFocused();
    const preview = review.getByRole("region", { name: "Card preview", exact: true });
    const reverse = preview.getByRole("button", { name: "Tidechannel Pathway", exact: true });
    await reverse.press("Enter");
    await expect(reverse).toHaveAttribute("aria-pressed", "true");
    await expect(preview.getByLabel("Oracle text").getByRole("img", { name: "blue mana" })).toBeVisible();
    await expect(origin).toHaveAttribute("aria-pressed", "false");
    await expect(page.locator("dialog:modal")).toHaveCount(1);

    await fixture.publish(untap(["A17", "A18"]), "active", [], lands.filter(land => land.id !== "A18"));
    await expect(origin).toBeDisabled();
    await expect(reverse).toHaveCount(0);
    await expect(review).not.toContainText("Barkchannel Pathway");
    await below.press("Space");
    await expect(below).toHaveAttribute("aria-pressed", "true");
    expect(fixture.commands).toHaveLength(0);
    await review.getByTestId("submit-choice").press("Enter");
    await expect.poll(() => fixture.commands.map(command => command.choices))
      .toEqual([{ objects: [column!.below!.replace("choice-objects-", "")] }]);
  });

  test(`@browser-lifecycle @T31 compares identical lands without changing the staged choice at ${viewport.width}`, async ({ page }) => {
    await quietTable(page);
    await page.setViewportSize(viewport);
    const fixture = await table(page, {}, "A", "/tabletop");
    const island = { cid: "00000017", n: "Island", t: "Basic Land — Island", o: "{T}: Add {U}." };
    await page.route("**/api/v1/cards/00000017/image?**", route => route.fulfill({
      contentType: "image/svg+xml",
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="488" height="680"><rect width="488" height="680" fill="#153c65"/></svg>',
    }));
    fixture.setDefinitions([island]);
    const ours = [{ ...island, id: "A17", tap: 1 }, { ...island, id: "A18", tap: 1 }];
    const borrowed = { ...island, id: "D19", owner: "C", ctl: "D", tap: 1, o: "Borrowed Island rules" };
    const ownership = {
      A17: { owner: "A", controller: "A" },
      A18: { owner: "A", controller: "A" },
      D19: { owner: "C", controller: "D" },
    };
    const untap = (revoked = false) => {
      const decision = modal("review-lands", [{ ...singletonCard, label: "Lands to untap", minimum: 0, maximum: 3, required: false,
        options: [
          { label: "Island", value: "A17" },
          { label: "Island", value: "A18" },
          { label: "Island", value: "D19", ...(revoked ? { available: false } : {}) },
        ],
      }], "choose_untap_lands");
      decision.ctx = { ...decision.ctx, prompt: "Untap up to three lands.", land_ownership: ownership };
      return decision;
    };
    fixture.setAdditionalBoards({ D: { bf: [borrowed], life: 40, in: 1, lib_n: 90, hand_n: 0 } });
    await fixture.publish(untap(), "active", [], ours);
    const surface = page.getByTestId("adaptive-decision");
    await expect(surface).toHaveAttribute("data-decision-presentation", "wide-dock");
    const first = surface.getByRole("button", { name: /Island, Copy 1 of 3, Owner Seat A, Battlefield, Tapped/ });
    const second = surface.getByRole("button", { name: /Island, Copy 2 of 3, Owner Seat A, Battlefield, Tapped/ });
    const third = surface.getByRole("button", { name: /Island, Copy 3 of 3, Owner Seat C, Controlled by Seat D, Battlefield, Tapped/ });
    async function borrowedLabelsFit() {
      return third.locator(".card-choice-location").evaluate(node =>
        node.getBoundingClientRect().bottom <= node.closest("button")!.getBoundingClientRect().bottom - 1);
    }
    await expect.poll(borrowedLabelsFit).toBe(true);
    await first.hover();
    await expect(page.locator('[data-card-ref="A17"][data-choice-highlight]')).toHaveCount(1);
    await expect(page.locator('[data-card-ref="A18"][data-choice-highlight]')).toHaveCount(0);
    await second.click();
    await third.hover();
    await expect(second).toHaveAttribute("aria-pressed", "true");
    expect(fixture.commands).toHaveLength(0);

    const open = surface.getByRole("button", { name: "Review cards" });
    await open.click();
    const review = page.locator("dialog:modal").filter({ hasText: "Back to choices" });
    await expect(review).toBeVisible();
    await expect(review.getByTestId("choice-objects-A18")).toBeFocused();
    await page.setViewportSize(viewport.width === 1366 ? { width: 1920, height: 1080 } : { width: 1366, height: 768 });
    await expect(review.getByTestId("choice-objects-A18")).toHaveAttribute("aria-pressed", "true");
    await page.setViewportSize(viewport);
    await expect(review.getByTestId("submit-choice")).toBeInViewport();
    await expect.poll(borrowedLabelsFit).toBe(true);
    const art = review.getByTestId("choice-objects-A18").locator("img");
    await expect(art).toHaveCSS("object-fit", "contain");
    await expect.poll(() => art.evaluate((node: HTMLImageElement) => node.naturalWidth)).toBe(488);
    const original = (await art.boundingBox())!.height;
    await review.getByRole("slider", { name: "Card size" }).fill("65");
    await expect.poll(async () => (await art.boundingBox())!.height).toBeLessThan(original * .86);
    await review.getByRole("combobox", { name: "Owner", exact: true }).selectOption("C");
    await expect(review.getByTestId("choice-objects-A18")).toHaveCount(0);
    await expect(review.getByLabel("Selected cards")).toContainText("Island · Copy 2");
    await expect(review.getByTestId("choice-objects-D19")).toBeVisible();
    await review.getByRole("combobox", { name: "Owner", exact: true }).selectOption("");
    await review.getByTestId("choice-objects-A18").focus();
    await page.keyboard.press("ArrowRight");
    await expect(review.getByTestId("choice-objects-D19")).toBeFocused();
    await expect(review.getByRole("region", { name: "Card preview" })).toContainText("Borrowed Island rules");
    await review.getByTestId("choice-objects-D19").press("Space");
    await expect(review.getByTestId("choice-objects-D19")).toHaveAttribute("aria-pressed", "true");
    expect(fixture.commands).toHaveLength(0);
    await fixture.publish(untap(true), "active", [], ours);
    await expect(review).toBeVisible();
    await expect(review.getByTestId("choice-objects-D19").locator("img")).toHaveCount(0);
    await expect(review.getByRole("region", { name: "Card preview" })).not.toContainText("Borrowed Island rules");
    await expect(review.getByTestId("choice-objects-A18")).toHaveAttribute("aria-pressed", "true");
    await expect(review.getByTestId("choice-objects-A18")).toBeFocused();
    await expect(review.getByRole("status").filter({ hasText: "Some selected cards are unavailable." })).toBeVisible();
    await review.getByRole("button", { name: "Back to choices", exact: true }).press("Escape");
    await expect(review).toHaveCount(0);
    await expect(open).toBeFocused();
    await expect(second).toHaveAttribute("aria-pressed", "true");
    expect(fixture.commands).toHaveLength(0);
    await surface.getByTestId("submit-choice").click();
    await expect.poll(() => fixture.commands.length).toBe(1);
    expect(fixture.commands[0].choices).toEqual({ objects: ["A18"] });
  });
}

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
    if (stop) await existingGameStops(page, {holdNewStack: true});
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
  await existingGameStops(page, { holdCounterableSpells: true });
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
  const own = [{ ...stack[0], ctl: "A", label: "Nim Deathmantle" }];
  await fixture.publish(payment("can-pay-own", true), "active", own);
  await expect(page.getByRole("radio", { name: "Pay", exact: true })).toBeVisible();
  await fixture.publish(payment("cannot-pay-own", false), "active", own);
  await expect.poll(() => fixture.commands.map((command) => command.choices)).toEqual([{ pay: false }]);
  await fixture.publish(payment("cannot-pay", false, true), "active", stack);
  await expect.poll(() => fixture.commands.map((command) => command.choices)).toEqual([{ pay: false }, { pay: false }]);
  await fixture.publish(null);
  await page.getByTestId("auto-pass-toggle").click();
  await fixture.publish(payment("autopass-off", false, true), "active", stack);
  await expect(page.getByRole("radio", { name: "Decline", exact: true })).toBeVisible();
  expect(fixture.commands).toHaveLength(2);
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
  }], "discard_cards"), kind: "cleanup.discard", ctx: { count: 2 } };
  await fixture.publish(discard, "active", [], [], undefined, cards);
  const tray = page.getByTestId("adaptive-decision");
  await tray.getByRole("button", { name: "Review cards", exact: true }).click();
  const dialog = page.locator("dialog:modal").filter({ hasText: "Back to choices" });
  await expect(dialog).toBeVisible();
  const first = dialog.getByTestId("choice-cards-A1");
  expect((await first.boundingBox())!.width).toBeGreaterThan(140);
  expect((await dialog.locator(".card-choice-preview").boundingBox())!.width).toBeGreaterThan(285);
  await first.click();
  await dialog.getByTestId("choice-cards-A2").click();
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

for (const fastEmpty of [false, true]) {
  test(`@browser-rules @T26 holds the first empty window of the scoped turn with fast empty ${fastEmpty ? "on" : "off"}`, async ({ page }) => {
    await existingGameStops(page, { seatPriorityStops: { B: ["precombat_main"] } });
    const fixture = await table(page, { autoPass: true }, "B", "/tabletop");
    if (fastEmpty) fixture.enableFastEmptyPriority();
    const priority = (id: string): Decision => ({
      id, kind: "priority", actor: "A", sim: 0, allow: ["pass"], cap: "cap:" + id, ctx: {},
      legal_actions: [{ id: "pass", action: "pass" }],
    });
    const spell = { id: "S2", kind: "spell", ctl: "B", label: "Opponent spell" };
    await fixture.publish(priority("stack-before-empty"), "active", [spell]);
    await expect.poll(() => fixture.commands.map(command => command.decision_id)).toEqual(["stack-before-empty"]);
    await fixture.publish(priority("first-eligible-empty"));
    await expect(page.getByTestId("priority-label")).toHaveText("First main phase");
    const stops = page.locator("[data-priority-stops]");
    await stops.press("Enter");
    await expect(page.getByTestId("priority-stop-sync")).toHaveText(fastEmpty ? "Synced with match" : "Managed by this browser");
    if (fastEmpty) expect(fixture.priorityHolds.at(-1)).toMatchObject({
      steps: [], seat_steps: { B: ["precombat_main"] }, preserve_empty: false,
    });
    else expect(fixture.priorityHolds).toHaveLength(0);
    const phaseVisit = page.getByTestId("priority-stop-visit");
    await expect(page.getByRole("list", { name: "Configured phase stops" })).toContainText("Seat B");
    await expect(page.getByRole("list", { name: "Configured phase stops" })).toContainText("First main phase");
    await expect(phaseVisit).toHaveText("Priority held · Seat B · Turn 1 · First main phase");
    expect(fixture.commands.map(command => command.decision_id)).toEqual(["stack-before-empty"]);
    await page.getByTestId("action-pass").press("Enter");
    await expect.poll(() => fixture.commands.map(command => command.decision_id))
      .toEqual(["stack-before-empty", "first-eligible-empty"]);
    await expect(phaseVisit).toHaveText("Released · Seat B · Turn 1 · First main phase");
    await fixture.publish(priority("same-visit"));
    await expect.poll(() => fixture.commands.map(command => command.decision_id))
      .toEqual(["stack-before-empty", "first-eligible-empty", "same-visit"]);
    await expect(phaseVisit).toHaveText("Released · Seat B · Turn 1 · First main phase");

    fixture.showTurn("C", "precombat_main", "main");
    await fixture.publish(priority("unscoped-seat"));
    await expect(phaseVisit).toHaveCount(0);
    await expect.poll(() => fixture.commands.map(command => command.decision_id))
      .toEqual(["stack-before-empty", "first-eligible-empty", "same-visit", "unscoped-seat"]);
  });
}

test("@browser-rules @T26 distinguishes extra combat, damage steps and cleanup priority", async ({ page }) => {
  await existingGameStops(page, { priorityStops: [
    "declare_attackers", "first_strike_damage", "combat_damage", "cleanup",
  ] });
  const fixture = await table(page, { autoPass: true }, "B", "/tabletop");
  const pass = (id: string): Decision => ({
    id, kind: "priority", actor: "A", sim: 0, allow: ["pass"], cap: "cap:" + id, ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }],
  });
  const expected: string[] = [];
  async function observe(id: string, cause?: string) {
    await fixture.publish(pass(id));
    if (cause) {
      await expect(page.getByTestId("priority-label")).toHaveText(cause);
      expect(fixture.commands.map(command => command.decision_id)).toEqual(expected);
      await page.getByTestId("action-pass").press("Enter");
    }
    expected.push(id);
    await expect.poll(() => fixture.commands.map(command => command.decision_id)).toEqual(expected);
  }

  fixture.showTurn("B", "combat", "declare_attackers");
  fixture.showCombat({ atk: {} });
  await observe("no-attackers");
  fixture.showCombat({ atk: { B17: "A" } });
  await observe("declared-attackers", "After attackers are declared");

  fixture.showTurn("B", "combat", "combat_damage");
  fixture.showCombat({ first_strike_step: true, damage_step: 1, atk: { B17: "A" } });
  await observe("first-strike-damage", "After first-strike damage");
  fixture.showCombat({ first_strike_step: true, damage_step: 2, atk: { B17: "A" } });
  await observe("ordinary-damage", "After combat damage");

  fixture.showTurn("B", "postcombat_main", "main");
  fixture.showCombat({});
  await observe("between-combats");
  fixture.showTurn("B", "combat", "declare_attackers");
  fixture.showCombat({ atk: { B18: "A" } });
  await observe("extra-combat-attackers", "After attackers are declared");

  fixture.showTurn("B", "ending", "cleanup");
  await fixture.publish(null);
  await expect(page.getByTestId("priority-label")).not.toHaveText("Cleanup priority");
  expect(fixture.commands.map(command => command.decision_id)).toEqual(expected);
  await observe("legal-cleanup-priority", "Cleanup priority");
});

function activityPriority(id: string, ctx: Record<string, JsonValue> = {}): Decision {
  return { id, kind: "priority", actor: "A", sim: 0, allow: ["pass"], cap: "cap:" + id, ctx,
    legal_actions: [{ id: "pass", action: "pass" }] };
}

test("@browser-rules @T26 applies separate new spell and ability stops", async ({ page }) => {
  await existingGameStops(page, {holdNewStack:true,holdNewSpells:false});
  const fixture = await table(page, { autoPass: true }, "B", "/tabletop");
  const spell = { id: "S1", kind: "spell", ctl: "B", label: "Opponent spell" };
  const ability = { id: "S2", kind: "triggered_ability", ctl: "B", label: "Opponent trigger" };
  await fixture.publish(activityPriority("new-spell-skipped"), "active", [spell]);
  await expect.poll(() => fixture.commands.map(command => command.decision_id)).toEqual(["new-spell-skipped"]);

  await page.locator("[data-priority-stops]").press("Enter");
  const panel = page.locator(".priority-controls-panel");
  await expect(panel.getByRole("checkbox", { name: "New spell", exact: true })).not.toBeChecked();
  await expect(panel.getByRole("checkbox", { name: "New ability", exact: true })).toBeChecked();
  await expect(panel.getByRole("checkbox", { name: "Target my creatures", exact: true })).toBeVisible();
  await expect(panel.getByRole("checkbox", { name: "Attack me", exact: true })).toBeVisible();
  await expect(panel.getByRole("checkbox", { name: "Counterable spell or ability", exact: true })).toBeVisible();

  await fixture.publish(activityPriority("new-ability-held"), "active", [ability, spell]);
  await expect(page.getByTestId("priority-label")).toHaveText("New ability on the stack");
  expect(fixture.commands).toHaveLength(1);
  await page.getByTestId("action-pass").press("Enter");
  await expect.poll(() => fixture.commands.map(command => command.decision_id)).toEqual(["new-spell-skipped", "new-ability-held"]);
  await fixture.publish(activityPriority("same-ability-released"), "active", [ability, spell]);
  await expect.poll(() => fixture.commands.map(command => command.decision_id))
    .toEqual(["new-spell-skipped", "new-ability-held", "same-ability-released"]);
});

test("@browser-rules @T26 stops on an exact creature target or opposing attack on the pilot", async ({ page }) => {
  await existingGameStops(page, { holdTargetedCreatures: true, holdOpponentAttacks: true });
  const fixture = await table(page, { autoPass: true, holdTargetedCreatures: true, holdOpponentAttacks: true }, "B", "/tabletop");
  fixture.enableFastEmptyPriority();
  const battlefield = [{ id: "A17", n: "My creature", t: "Creature" }, { id: "A18", n: "My artifact", t: "Artifact" }];
  const targeted = { id: "S1", kind: "spell", ctl: "B", label: "Opponent spell" };
  const commands: string[] = [];
  async function window(id: string, stack: Record<string, JsonValue>[], reason?: string) {
    await fixture.publish(activityPriority(id), "active", stack, battlefield, []);
    if (reason) {
      await expect(page.getByTestId("priority-label")).toHaveText(reason);
      expect(fixture.commands.map(command => command.decision_id)).toEqual(commands);
      await page.getByTestId("action-pass").press("Enter");
    }
    commands.push(id);
    await expect.poll(() => fixture.commands.map(command => command.decision_id)).toEqual(commands);
  }
  await window("artifact-only", [{ ...targeted, targets: ["A18"] }]);
  expect(fixture.priorityHolds.at(-1)).toMatchObject({ preserve_empty: true });
  await window("redirected-to-creature", [{ ...targeted, targets: ["A17"] }], "Your creature was targeted");
  await window("acknowledged-target", [{ ...targeted, targets: ["A17"] }]);
  await window("own-target", [{ ...targeted, id: "S2", ctl: "A", targets: ["A17"] }]);

  fixture.showTurn("B", "combat", "declare_attackers");
  fixture.showCombat({ atk: { B17: "C" } });
  await window("another-defender", []);
  fixture.showCombat({ atk: { B17: "C", B18: "A" } });
  await window("attack-on-pilot", [], "You are being attacked");
  fixture.showTurn("B", "combat", "declare_blockers");
  await window("same-attack", []);
  fixture.showTurn("B", "postcombat_main", "main");
  fixture.showCombat({});
  await window("between-attacks", []);
  fixture.showTurn("B", "combat", "declare_attackers");
  fixture.showCombat({ atk: { B18: "A" } });
  await window("same-creature-extra-combat", [], "You are being attacked");
});

test("@browser-rules @T26 holds only abilities covered by the current pilot's counter offer", async ({ page }) => {
  await existingGameStops(page, { holdCounterableSpells: true });
  const fixture = await table(page, { autoPass: true, holdCounterableSpells: true }, "B", "/tabletop");
  const ability = { id: "S1", kind: "activated_ability", ctl: "B", label: "Draw a card", n: "Source artifact" };
  await fixture.publish(activityPriority("no-counter-offer"), "active", [ability]);
  await expect.poll(() => fixture.commands.map(command => command.decision_id)).toEqual(["no-counter-offer"]);
  const ready = { counterable_abilities: [ability.id] };
  await fixture.publish(activityPriority("ability-counter-available", ready), "active", [ability]);
  await expect(page.getByTestId("priority-label")).toHaveText("Can counter Draw a card");
  expect(fixture.commands).toHaveLength(1);
  await page.getByTestId("action-pass").press("Enter");
  await expect.poll(() => fixture.commands.map(command => command.decision_id))
    .toEqual(["no-counter-offer", "ability-counter-available"]);
  await fixture.publish(activityPriority("same-counter-released", ready), "active", [ability]);
  await expect.poll(() => fixture.commands.map(command => command.decision_id))
    .toEqual(["no-counter-offer", "ability-counter-available", "same-counter-released"]);
});

test("@browser-lifecycle @T26 an unlocked table keeps scoring in the background until muted", async ({page}) => {
  await page.setViewportSize({width:1920,height:1080});
  await page.addInitScript(() => {
    const contexts: AudioContext[] = [];
    const Native = window.AudioContext;
    window.AudioContext = class extends Native {
      constructor(options?: AudioContextOptions) { super(options); contexts.push(this); }
    };
    let starts = 0;
    for (const ctor of [OscillatorNode, AudioBufferSourceNode]) {
      const original = ctor.prototype.start;
      ctor.prototype.start = function (...args: number[]) {
        starts++;
        Reflect.apply(original, this, args);
      };
    }
    Object.assign(window, {audioProbe: () => ({running: contexts.some(c => c.state === "running"), starts})});
  });
  const fixture = await table(page, {autoPass:false}, "A", "/tabletop");
  await fixture.publish(null);
  const probe = () => page.evaluate(() =>
    (window as Window & { audioProbe(): {running: boolean; starts: number} }).audioProbe());
  await expect(page.getByTestId("meridian-field").locator("canvas")).toHaveAttribute("data-environment", /.+/);
  const volume = page.locator("[data-meridian-volume]").first();
  await volume.getByRole("button",{name:"Mute game audio",exact:true}).click();
  await volume.getByRole("button",{name:"Unmute game audio",exact:true}).click();
  await expect.poll(async () => (await probe()).running).toBe(true);
  await expect.poll(async () => (await probe()).starts).toBeGreaterThan(0);
  const initial = await probe();
  await page.evaluate(() => {
    Object.defineProperties(document, {
      hidden: {configurable:true,value:true},
      visibilityState: {configurable:true,value:"hidden"},
    });
    window.dispatchEvent(new Event("blur"));
    document.dispatchEvent(new Event("visibilitychange"));
  });
  // Recorded scores prequeue one section of up to 18 seconds. Wait
  // for a new scheduled source across that boundary on a hidden tab.
  await expect.poll(async () => (await probe()).starts, {timeout:25_000}).toBeGreaterThan(initial.starts);
  expect((await probe()).running).toBe(true);
  await page.evaluate(() => {
    Reflect.deleteProperty(document,"hidden");
    Reflect.deleteProperty(document,"visibilityState");
    document.dispatchEvent(new Event("visibilitychange"));
    window.dispatchEvent(new Event("focus"));
  });
  await page.getByRole("button",{name:"Mute game audio",exact:true}).first().click();
  await expect.poll(async () => (await probe()).running).toBe(false);
  expect(fixture.commands).toHaveLength(0);
});

function policySnapshot(revision: string, holds: EmptyPriorityHolds | null, requestId?: string): PriorityPolicySnapshot {
  return { holds, defaults: { steps: ["upkeep"], preserve_empty: false }, policy: {
    version: 1, seat: "A", revision, request_id: requestId, enforced_by: "match", scopes: ["empty_windows"],
    applies_after: { state_revision: 4, turn_sequence: 1, decision_id: "upkeep-priority" },
  } };
}

const policyPriority: Decision = {
  id: "upkeep-priority", kind: "priority", actor: "A", sim: 0, allow: ["pass"], cap: "cap:upkeep-priority", ctx: {},
  legal_actions: [{ id: "pass", action: "pass" }],
};

test("@browser-lifecycle @T27 a fresh match starts without account stops and reload restores this game", async ({ page }) => {
  const fixture = await table(page, { autoPass: true, priorityStops: ["upkeep","end_step"],
    seatPriorityStops: { B: ["precombat_main"] }, holdNewStack: true, holdOpponentAttacks: true }, "A", "/tabletop");
  fixture.enableFastEmptyPriority();
  fixture.showTurn("A", "beginning", "upkeep");
  let current = policySnapshot("0".repeat(32), null);
  const writes: EmptyPriorityHolds[] = [];
  await page.route("**/api/v1/games/*/priority-holds", async route => {
    if (route.request().method() !== "GET") {
      const {policy,...holds} = route.request().postDataJSON();
      writes.push(holds);
      current = policySnapshot(String(writes.length).repeat(32), holds, policy.request_id);
    }
    await route.fulfill({json: current});
  });
  await fixture.publish(policyPriority);
  await expect.poll(() => writes[0]).toMatchObject({steps: [], preserve_empty: false});
  await expect.poll(() => fixture.commands.map(command=>command.decision_id)).toEqual(["upkeep-priority"]);
  const summary = page.locator("[data-priority-stops]");
  await expect(summary).toHaveText("Priority stops");
  await summary.press("Enter");
  const panel = page.locator(".priority-controls-panel");
  await expect(panel.getByText("No phase stops set.")).toBeVisible();
  await expect(panel.getByRole("checkbox",{name:"Attack me"})).not.toBeChecked();
  await panel.getByRole("checkbox",{name:"Attack me"}).check();
  await expect.poll(() => writes.at(-1)?.preserve_empty).toBe(true);
  await fixture.reloadAndWaitForStream();
  await fixture.publish(null);
  await summary.press("Enter");
  await expect(panel.getByRole("checkbox",{name:"Attack me"})).toBeChecked();
});

test("@browser-lifecycle @T27 waits for acknowledgement and retries a match save with its original request ID", async ({ page }) => {
  const fixture = await table(page, { autoPass: true }, "A", "/tabletop");
  fixture.enableFastEmptyPriority();
  fixture.showTurn("A", "beginning", "upkeep");
  const writes: Array<EmptyPriorityHolds & { policy: PriorityPolicyEdit }> = [];
  const defaultsWrites: unknown[] = [];
  let accountFails = true;
  let current = policySnapshot("1".repeat(32), null);
  let release!: () => void;
  const delayed = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/api/v1/me/table-preferences", async route => {
    if (route.request().method() !== "PATCH") return route.fallback();
    defaultsWrites.push(route.request().postDataJSON());
    if (accountFails) return route.fulfill({ status: 503, json: { detail: "Account store unavailable" } });
    return route.fulfill({ json: { guest_id: guestId, preferences: { priorityStops: ["upkeep", "draw"] }, colors: null } });
  });
  await page.route("**/api/v1/games/*/priority-holds", async route => {
    if (route.request().method() === "GET") return route.fulfill({ json: current });
    const { policy, ...holds } = route.request().postDataJSON() as EmptyPriorityHolds & { policy: PriorityPolicyEdit };
    writes.push({ ...holds, policy });
    expect(policy.expected_revision).toBe(current.policy.revision);
    if (writes.length === 1) await delayed;
    if (writes.length === 2) return route.fulfill({ status: 503, json: { detail: "Write unavailable" } });
    current = policySnapshot(String(writes.length + 1).repeat(32), holds, policy.request_id);
    return route.fulfill({ json: current });
  });
  await fixture.publish({...policyPriority, legal_actions: [...policyPriority.legal_actions,
    {id:"respond",action:"cast",label:"Response",card:"A5"}]});
  await page.locator("[data-priority-stops]").press("Enter");
  const panel = page.locator(".priority-controls-panel");
  await expect.poll(() => writes.length).toBe(1);
  expect(writes[0].steps).toEqual([]);
  await expect(panel.getByRole("status").filter({ hasText: "Syncing priority stops…" })).toBeVisible();
  expect(fixture.commands).toHaveLength(0);
  release();
  await expect(page.getByTestId("priority-stop-sync")).toHaveText("Synced with match");
  await expect(page.getByTestId("priority-stop-revision")).toContainText("After decision upkeep-priority");
  await panel.getByText("More stop options", { exact: true }).click();
  await expect(panel.getByRole("button", { name: "Upkeep", exact: true })).toHaveAttribute("aria-pressed", "false");

  await panel.getByRole("button", { name: "Draw step", exact: true }).click();
  await expect(panel.getByText("Match stops not applied.")).toBeVisible();
  expect(defaultsWrites).toHaveLength(0);
  await panel.getByRole("button", { name: "Save stop preset" }).click();
  await expect(panel.getByText("Stop preset not saved.")).toBeVisible();
  expect(defaultsWrites).toHaveLength(1);
  await panel.getByRole("button", { name: "Retry syncing priority stops" }).click();
  await expect(page.getByTestId("priority-stop-sync")).toHaveText("Synced with match");
  expect(writes[2]).toEqual(writes[1]);
  await expect(panel.getByText("Stop preset not saved.")).toBeVisible();
  accountFails = false;
  await panel.getByRole("button", { name: "Retry saving preset" }).click();
  await expect(panel.getByText("Stop preset saved.")).toBeVisible();
  expect(defaultsWrites[1]).toEqual(defaultsWrites[0]);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T27 compares a conflicting edit and re-reads the latest policy on reconnect", async ({ page }) => {
  const fixture = await table(page, { autoPass: true, priorityStops: ["draw"] }, "A", "/tabletop");
  fixture.enableFastEmptyPriority();
  fixture.showTurn("A", "beginning", "upkeep");
  let current = policySnapshot("1".repeat(32), { steps: ["upkeep"], preserve_empty: false });
  const writes: Array<EmptyPriorityHolds & { policy: PriorityPolicyEdit }> = [];
  let reads = 0;
  await page.route("**/api/v1/games/*/priority-holds", async route => {
    if (route.request().method() === "GET") {
      reads++;
      return route.fulfill({ json: current });
    }
    const { policy, ...holds } = route.request().postDataJSON() as EmptyPriorityHolds & { policy: PriorityPolicyEdit };
    writes.push({ ...holds, policy });
    if (policy.expected_revision !== current.policy.revision) {
      return route.fulfill({ status: 409, json: { detail: { code: "priority_policy_conflict" } } });
    }
    current = policySnapshot("7".repeat(32), holds, policy.request_id);
    return route.fulfill({ json: current });
  });
  await fixture.publish(policyPriority);
  await page.locator("[data-priority-stops]").press("Enter");
  const panel = page.locator(".priority-controls-panel");
  await panel.getByText("More stop options", { exact: true }).click();
  const pressed = (name: string) => panel.getByRole("button", { name, exact: true });
  await expect(page.getByTestId("priority-stop-revision")).toContainText("11111111");
  expect(writes).toHaveLength(0);
  await expect(pressed("Upkeep")).toHaveAttribute("aria-pressed", "true");
  await expect(pressed("Draw step")).toHaveAttribute("aria-pressed", "false");

  current = policySnapshot("2".repeat(32), { steps: ["upkeep", "end_step"], preserve_empty: false });
  await pressed("Draw step").click();
  await expect(panel.getByText("Match stops changed elsewhere.")).toBeVisible();
  expect(writes).toHaveLength(1);
  await expect(page.getByTestId("priority-stop-sync")).toHaveCount(0);
  await panel.getByRole("button", { name: "Use match stops" }).click();
  await expect(page.getByTestId("priority-stop-revision")).toContainText("22222222");
  await expect(pressed("Draw step")).toHaveAttribute("aria-pressed", "false");
  await expect(pressed("End step")).toHaveAttribute("aria-pressed", "true");
  expect(writes).toHaveLength(1);

  current = policySnapshot("3".repeat(32), { steps: ["upkeep", "cleanup"], preserve_empty: true });
  await fixture.reconnect();
  await fixture.publish(policyPriority);
  await expect(page.getByTestId("priority-stop-revision")).toContainText("33333333");
  await expect(pressed("Cleanup priority")).toHaveAttribute("aria-pressed", "true");
  await expect(pressed("End step")).toHaveAttribute("aria-pressed", "false");
  await expect(page.getByTestId("hold-priority-toggle")).toHaveAttribute("aria-pressed", "true");
  expect(writes).toHaveLength(1);
  expect(reads).toBe(3);

  current = policySnapshot("4".repeat(32), { steps: ["upkeep", "end_step"], preserve_empty: false });
  await pressed("Draw step").click();
  await expect(panel.getByText("Match stops changed elsewhere.")).toBeVisible();
  expect(writes).toHaveLength(2);
  await panel.getByRole("button", { name: "Apply my stops" }).click();
  await expect(page.getByTestId("priority-stop-revision")).toContainText("77777777");
  expect(writes).toHaveLength(3);
  expect(writes[2].policy.expected_revision).toBe("4".repeat(32));
  expect(writes[2].steps).toEqual(["upkeep", "draw", "cleanup"]);
  expect(writes[2].preserve_empty).toBe(true);
  expect(reads).toBe(4);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle planned restart retains the board and waits for the next full projection", async ({ page }) => {
  const fixture = await table(page, {autoPass:false}, "A", "/tabletop");
  const card = { id:"A11", n:"Llanowar Elves", t:"Creature", p:1, q:1 };
  await fixture.publish(activityPriority("before"), "active", [], [card]);
  const field = page.getByTestId("meridian-field");
  await expect(field.locator('[data-card-ref="A11"]')).toBeVisible();
  await fixture.reconnect();
  await expect(page.getByText("Your match will resume momentarily.")).toBeVisible();
  await expect(field.locator('[data-card-ref="A11"]')).toBeVisible();
  expect(fixture.commands).toHaveLength(0);
  await fixture.publish(activityPriority("after"), "active", [], [card]);
  await expect(page.getByText("Your match will resume momentarily.")).toHaveCount(0);
  await expect(page.getByTestId("action-pass")).toBeEnabled();
  await page.getByTestId("action-pass").click();
  await expect.poll(()=>fixture.commands.map(move=>move.decision_id)).toEqual(["after"]);
});

test("@browser-lifecycle @T27 never yields on a mismatched priority acknowledgement", async ({ page }) => {
  const fixture = await table(page, { autoPass: true }, "A", "/tabletop");
  fixture.enableFastEmptyPriority();
  fixture.showTurn("A", "beginning", "upkeep");
  const writes: PriorityPolicyEdit[] = [];
  const initial = policySnapshot("1".repeat(32), null);
  let valid = false;
  const defaults = { steps: [], preserve_empty: false };
  await page.route("**/api/v1/games/*/priority-holds", async route => {
    if (route.request().method() === "GET") return route.fulfill({ json: { ...initial, defaults } });
    const { policy, ...holds } = route.request().postDataJSON() as EmptyPriorityHolds & { policy: PriorityPolicyEdit };
    writes.push(policy);
    return route.fulfill({ json: policySnapshot("2".repeat(32), holds, valid ? policy.request_id : "3".repeat(32)) });
  });
  await fixture.publish(policyPriority);
  await page.locator("[data-priority-stops]").press("Enter");
  const panel = page.locator(".priority-controls-panel");
  await expect(panel.getByText("Match stops not applied.")).toBeVisible();
  await expect(page.getByTestId("priority-stop-sync")).toHaveCount(0);
  await expect(page.getByTestId("action-pass")).toBeEnabled();
  expect(fixture.commands).toHaveLength(0);
  expect(fixture.priorityHolds).toHaveLength(0);
  valid = true;
  await panel.getByRole("button", { name: "Retry syncing priority stops" }).click();
  await expect(page.getByTestId("priority-stop-sync")).toHaveText("Synced with match");
  expect(writes[1]).toEqual(writes[0]);
  await expect.poll(() => fixture.commands.map(command => command.decision_id)).toEqual(["upkeep-priority"]);
});

test("@browser-rules @T28 a declined activation stops once per turn until its legal options change", async ({ page }) => {
  await quietTable(page);
  const fixture = await table(page, { autoPass:true, autoMana:true }, "A", "/tabletop");
  fixture.enableFastEmptyPriority();
  const source = {id:"A17", n:"Endless Atlas", t:"Artifact"};
  const offer = (id: string, amount: number) => {
    const decision = feederPriority(id, "Draw a card");
    decision.ctx = { manual_main_priority:true };
    decision.legal_actions = decision.legal_actions.map(action => action.action === "activate"
      ? {...action, expiry_revision:Number(id), proposal_fingerprint:id, cost_summary:{tap:true, m:{GENERIC:amount}}}
      : action);
    return fixture.publish(decision, "active", [], [source], []);
  };
  fixture.showTurn("A", "precombat_main", "main", 1);
  await offer("11", 2);
  const pass = page.getByTestId("action-pass");
  await expect(pass).toBeEnabled();
  await pass.click();
  await expect.poll(() => fixture.commands.length).toBe(1);
  await fixture.publish(null);
  await offer("12", 2);
  await expect.poll(() => fixture.commands.map(c => c.decision_id)).toEqual(["11","12"]);
  await offer("13", 1);
  await expect(pass).toBeEnabled();
  expect(fixture.commands).toHaveLength(2);
  fixture.showTurn("B", "precombat_main", "main", 2);
  await offer("14", 2);
  await expect(pass).toBeEnabled();
  expect(fixture.commands).toHaveLength(2);
});

test("@browser-rules @T28 auto-passes exhausted mains but keeps a legal play", async ({ page }) => {
  const fixture = await table(page, { autoPass: true, autoMana: true }, "A", "/tabletop");
  fixture.enableFastEmptyPriority();
  const empty: Decision = {
    id: "exhausted", kind: "priority", actor: "A", sim: 0, allow: ["pass"], cap: "example",
    ctx: { manual_main_priority: true }, legal_actions: [{ id: "pass", action: "pass" }],
  };
  await fixture.publish(empty);
  await expect.poll(() => fixture.commands.map(c => c.decision_id)).toEqual(["exhausted"]);
  fixture.showTurn("A", "postcombat_main", "main");
  await fixture.publish({ ...empty, id: "with-play", allow: ["pass", "cast"],
    legal_actions: [...empty.legal_actions, { action: "cast", id: "cast:One", card: "One" }],
  }, "active", [], [], [], [{ id: "One", n: "One" }]);
  await expect(page.getByTestId("action-pass")).toBeEnabled();
  await expect(page.getByTestId("priority-label")).toHaveText("Manual main priority");
  expect(fixture.commands.map(c => c.decision_id)).toEqual(["exhausted"]);
});

test("@browser-rules @T28 keeps engine-reserved main priority with hold priority enabled", async ({ page }) => {
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  fixture.enableFastEmptyPriority();
  const priority = (id: string): Decision => ({
    id, kind: "priority", actor: "A", sim: 0, allow: ["pass"], cap: "cap:" + id,
    ctx: { manual_main_priority: true }, legal_actions: [{ id: "pass", action: "pass" }],
  });
  await fixture.publish(priority("manual-main-one"));
  await expect(page.getByTestId("priority-label")).toHaveText("Manual main priority");
  expect(fixture.commands).toHaveLength(0);
  await page.getByTestId("action-pass").press("Enter");
  await expect.poll(() => fixture.commands.map(command => command.decision_id)).toEqual(["manual-main-one"]);

  fixture.showTurn("A", "postcombat_main", "main");
  await fixture.publish(priority("manual-main-two"));
  await expect(page.getByTestId("priority-label")).toHaveText("Manual main priority");
  expect(fixture.commands).toHaveLength(1);
  await page.getByRole("button", { name: "End turn", exact: true }).press("Enter");
  await expect.poll(() => fixture.commands.map(({ decision_id, choices }) => [decision_id, choices])).toEqual([
    ["manual-main-one", {}], ["manual-main-two", { pass_turn_sequence: 1 }],
  ]);
});

function combatHit(id: number, options: { step?: number; code?: string; turn?: number; cardTarget?: boolean } = {}): Record<string, JsonValue> {
  const step = options.step ?? 1;
  return { id, c: options.code ?? "combat.damage", pub: true, motion: {
    v: 1, kind: "hits", turn: options.turn ?? 1, step, firstStrike: step === 1,
    hits: [{ source: { kind: "card", ref: "A17" }, amount: step === 1 ? 2 : 3,
      recipient: options.cardTarget ? { kind: "card", ref: "B21" } : { kind: "seat", ref: "B" } }],
  } };
}

const cueAttacker = { id: "A17", n: "Attacker", t: "Creature", p: 3, q: 3 };
function cuePriority(id: string): Decision {
  return { id, kind: "priority", actor: "A", sim: 0, allow: ["pass"], cap: "cap:" + id, ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }] };
}

test("@browser-rules @T29 plays confirmed steps after combat while the next decision is actionable", async ({ page }, info) => {
  await quietTable(page);
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  fixture.showTurn("A", "combat", "declare_attackers");
  await fixture.publish(cuePriority("during-attacks"), "active", [], [cueAttacker], []);
  const layer = page.getByTestId("meridian-combat-cues");
  const cues = layer.locator("[data-combat-cue]");
  await expect(layer).toHaveCount(1);
  await expect(page.getByTestId("meridian-field").locator('[data-card-ref="A17"]')).toBeVisible();
  fixture.showMotionEvents([combatHit(20, { code: "combat.attack" }), combatHit(21, { code: "effect.damage" })]);
  await fixture.publish(cuePriority("during-attacks"), "active", [], [cueAttacker], []);
  await expect(cues).toHaveCount(0);

  // Finish the initial WebGL setup before starting the live receipt-to-paint measurement.
  const renderer = page.getByTestId("meridian-field").locator("[data-field-paint] canvas:not([data-terrain-bridge])");
  await expect(renderer).toHaveAttribute("data-motion-programs", /^(ready|fallback)$/);
  await page.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
  fixture.showTurn("A", "postcombat_main", "main");
  const first = combatHit(22);
  const second = combatHit(23, { step: 2 });
  type DamagePaint = {
    receivedAt: number; installedAt: number; actionableFrameAt: number; actionable: boolean;
    hitRevision?: string; viewRevision?: string; steps: string[][]; duplicateLabels: boolean;
  };
  let sample: DamagePaint | undefined;
  const performanceSample = () => sample;
  const previousRevision = await page.locator(".game-shell").first().getAttribute("data-view-revision");
  expect(previousRevision).toMatch(/^\d+$/);
  await page.exposeFunction("recordTestDamagePaint", (value: DamagePaint) => { sample = value; });
  await page.evaluate(() => {
    const target = window as unknown as { recordTestDamagePaint: (value: DamagePaint) => Promise<void> };
    const observer = new MutationObserver(() => {
      const hits = Array.from(document.querySelectorAll<HTMLElement>("[data-damage-revision]"));
      const active = document.querySelector<HTMLButtonElement>('[data-testid="decision-panel"][data-decision-id="second-main-after-damage"] [data-testid="action-pass"]');
      if (hits.length < 2 || !active) return;
      observer.disconnect();
      requestAnimationFrame(actionableFrameAt => {
        const sample = hits[0];
        const actionable = !active.disabled && !active.closest("[inert]");
        void target.recordTestDamagePaint({
          receivedAt: Number(sample.dataset.damageReceivedAt), installedAt: Number(sample.dataset.damageInstalledAt),
          actionableFrameAt, actionable, hitRevision: sample.dataset.damageRevision,
          viewRevision: document.querySelector<HTMLElement>(".game-shell")?.dataset.viewRevision,
          steps: hits.map(node => [node.dataset.damageStep!, node.dataset.firstStrike!,
            node.dataset.damageRecipient!, node.dataset.damageSource!]),
          duplicateLabels: new Set(hits.map(node => node.dataset.combatCue)).size !== hits.length,
        });
        if (actionable && sample.isConnected) active.click();
      });
    });
    observer.observe(document.body, {
      childList: true, subtree: true, attributeFilter: ["data-decision-id", "disabled", "inert"],
    });
  });
  fixture.showMotionEvents([first, second]);
  // Receive the browser's frame sample without trace snapshots during the measured paint.
  await fixture.publish(cuePriority("second-main-after-damage"), "active", [], [cueAttacker], [], [], undefined, false);
  await expect.poll(performanceSample).toMatchObject({
    actionable: true, steps: [["1", "true", "B", "A17"], ["2", "false", "B", "A17"]], duplicateLabels: false,
  });
  const presentation = performanceSample()!;
  expect(presentation.viewRevision).toBe(String(Number(previousRevision) + 1));
  expect(presentation.hitRevision).toBe(presentation.viewRevision);
  expect(presentation.installedAt).toBeGreaterThanOrEqual(presentation.receivedAt);
  expect(presentation.actionableFrameAt - presentation.installedAt).toBeLessThan(560);
  await info.attach("confirmed-hit-and-actionable-paint", { contentType: "application/json", body: JSON.stringify(presentation) });

  await expect.poll(() => fixture.commands.map(command => command.decision_id)).toEqual(["second-main-after-damage"]);

  await expect(cues).toHaveCount(0);
  fixture.showMotionEvents([first, second, combatHit(24, { turn: 9 })]);
  await fixture.publish(cuePriority("second-main-after-pass"), "active", [], [cueAttacker], []);
  await expect(cues).toHaveCount(0);
});

test("@browser-rules @T29 clears revoked or background cues and keeps reduced motion static", async ({ page }) => {
  await page.emulateMedia({ reducedMotion: "reduce" });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const defender = { id: "B21", n: "Defender", t: "Creature", p: 1, q: 3 };
  const offer = cuePriority("damage-review");
  fixture.showTurn("A", "combat", "combat_damage");
  const publish = (target: Record<string, JsonValue> = defender) => fixture.publish(offer, "active", [], [cueAttacker], [target]);
  await publish();
  const layer = page.getByTestId("meridian-combat-cues");
  const cues = layer.locator("[data-combat-cue]");
  await expect(layer).toHaveCount(1);
  await expect(page.getByTestId("meridian-field").locator('[data-card-ref="B21"]')).toBeVisible();
  await page.evaluate(() => {
    const state = window as unknown as { reducedCombatCue?: { text: string; mode?: string; animations: number } };
    const observer = new MutationObserver(() => {
      const hit = document.querySelector<HTMLElement>('[data-combat-cue="40/0"]');
      if (!hit) return;
      observer.disconnect();
      state.reducedCombatCue = {
        text: hit.textContent ?? "", mode: hit.dataset.contactMode, animations: hit.getAnimations({ subtree: true }).length,
      };
    });
    observer.observe(document.body, { childList: true, subtree: true });
  });
  fixture.showMotionEvents([combatHit(40, { cardTarget: true })]);
  await publish();
  await expect.poll(() => page.evaluate(() => (window as unknown as { reducedCombatCue: unknown }).reducedCombatCue))
    .toEqual({ text: "−2", mode: "amount", animations: 0 });
  fixture.showMotionEvents([]);
  await publish({ id: defender.id, n: "?", fd: 1 });
  await expect(cues).toHaveCount(0);

  const show = (value: "hidden" | "visible") => page.evaluate(visibility => {
    Object.defineProperty(document, "visibilityState", { configurable: true, value: visibility });
    document.dispatchEvent(new Event("visibilitychange"));
  }, value);
  await show("hidden");
  fixture.showMotionEvents([combatHit(41)]);
  await publish();
  await expect(cues).toHaveCount(0);
  await show("visible");
  fixture.showMotionEvents([combatHit(41)]);
  await publish();
  await expect(cues).toHaveCount(0);
  fixture.showMotionEvents([combatHit(42)], false);
  await publish();
  await expect(cues).toHaveCount(0);
  expect(fixture.commands).toHaveLength(0);
});

// A software renderer may need more than the cue lifetime for its first draw.
// Advance only the delivery frames manually. Expiry and idle checks use real time.
async function publishOnFreshFrames(page: Page, publish: () => Promise<void>) {
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 5_000));
  try {
    await publish();
    await page.clock.runFor(64);
  } finally {
    await page.clock.resume();
  }
}

test("@browser-lifecycle @T14 moves figures on turns, emotes and quiet beats and sleeps with motion reduced", async ({ page, browserName }, info) => {
  await page.clock.install();
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  let feeds = 0;
  let remote: Array<{ id: string; seat: string; preset: string; expires_in_ms: number }> = [];
  await page.route("**/api/v1/games/*/emotes", route => {
    feeds++;
    return route.fulfill({ json: { available: true, can_send: true, emotes: remote } });
  });
  await page.evaluate(() => {
    const results = window as unknown as { avatarCues: string[]; avatarDraws: number };
    results.avatarCues = [];
    results.avatarDraws = 0;
    const draw = WebGL2RenderingContext.prototype.drawElements;
    WebGL2RenderingContext.prototype.drawElements = function (...args) {
      draw.apply(this, args);
      if (this.canvas instanceof HTMLCanvasElement && this.canvas.closest("#meridian-battlefield")) results.avatarDraws++;
    };
    const observer = new MutationObserver(records => {
      for (const entry of records) {
        const element = entry.target;
        const attribute = entry.attributeName;
        if (element instanceof HTMLCanvasElement && attribute?.startsWith("data-avatar-cue-")) {
          const marker = element.getAttribute(attribute);
          if (marker) results.avatarCues.push(attribute + ":" + marker);
        }
      }
    });
    observer.observe(document, { attributes: true, subtree: true });
  });
  const seatC = { life: 40, hand_n: 7, lib_n: 91, in: 1, poison: 1, energy: 3 };
  const seatD = { life: 0, hand_n: 7, lib_n: 91, in: 1, counters: { experience: 1, poison: 0 } };
  fixture.setAdditionalBoards({ C: seatC, D: seatD });
  await fixture.publish(null, "active", [], [], []);
  const field = page.getByTestId("meridian-field");
  const canvas = field.locator("canvas");
  await expect(canvas).toBeVisible();
  await expect(field.locator("[data-avatar-portrait]")).toHaveCount(0);
  await expect(field.locator('[data-seat-target="C"]')).toHaveAccessibleDescription("1 poison counter, 3 energy counters");
  await expect(field.locator('[data-seat-target="D"]')).toHaveAccessibleName(/0 life/);
  await expect(field.locator('[data-player-counters="D"]')).toHaveText("XP1");
  await expect(field.getByRole("img", { name: "1 experience counter" })).toBeVisible();
  await expect(field.locator('[data-player-counters="C"] [data-player-counter]')).toHaveCount(2);
  await expect.poll(() => feeds).toBeGreaterThan(0);
  const cues = () => page.evaluate(() => (window as unknown as { avatarCues: string[] }).avatarCues);
  expect(await cues()).toHaveLength(0);

  fixture.showTurn("B", "beginning", "upkeep", 2);
  fixture.showPriority("B");
  fixture.showMotionEvents([]);
  await publishOnFreshFrames(page, () => fixture.publish(null, "active", [], [], []));
  await expect.poll(cues).toContain("data-avatar-cue-b:nod priority");
  await expect(canvas).not.toHaveAttribute("data-avatar-cue-b", /nod|priority/);
  await expect(page.getByText("Chat", { exact: true }).locator("..")).not.toHaveAttribute("open", "");
  remote = [{ id: "seat-c-hello", seat: "C", preset: "hello", expires_in_ms: 12_000 }];
  await expect.poll(cues).toContain("data-avatar-cue-c:emote");
  await expect(canvas).not.toHaveAttribute("data-avatar-cue-c", /emote/);

  const beforeIdle = await page.evaluate(()=>(window as any).avatarDraws);
  await expect.poll(() => page.evaluate(()=>(window as any).avatarDraws),{timeout:7600}).toBeGreaterThan(beforeIdle);
  await page.emulateMedia({reducedMotion:"reduce"});
  await page.waitForTimeout(500);
  const idleDraws = await page.evaluate(async () => {
    const count = () => (window as unknown as { avatarDraws: number }).avatarDraws;
    await new Promise<void>(resolve => window.requestAnimationFrame(() => window.requestAnimationFrame(() => resolve())));
    const settled = count();
    await new Promise<void>(resolve => window.setTimeout(resolve, 10_000));
    return count() - settled;
  });
  expect(idleDraws).toBe(0);
  await page.emulateMedia({reducedMotion:"no-preference"});
  expect(fixture.commands).toHaveLength(0);
  const folder = process.env.MTG_TABLETOP_EVIDENCE_DIR;
  if (folder) await page.screenshot({ path: folder + "/" + browserName + "-four-live-figures.png", animations: "disabled" });
  await canvas.evaluate(node => node.dispatchEvent(new Event("webglcontextlost", { cancelable: true })));
  await expect(field.locator("[data-avatar-portrait]")).toHaveCount(4);
  const stackToggle = field.getByRole("button", { name: "Show stack" });
  const retry = field.getByRole("button", { name: "Retry 3D board" });
  const checkFallback = async () => {
    const [exile, command, library, grave, stack, restore] = await Promise.all([
      field.getByTestId("zone-A-exile"), field.getByTestId("zone-A-command"),
      field.getByTestId("zone-A-library"), field.getByTestId("zone-A-graveyard"), stackToggle, retry,
    ].map(node => node.boundingBox()));
    expect(exile!.x + exile!.width).toBeLessThan(command!.x);
    expect(library!.x + library!.width).toBeLessThan(grave!.x);
    expect(stack!.x + stack!.width).toBeLessThan(restore!.x);
  };
  await checkFallback();
  if (folder) await page.screenshot({ path: folder + "/" + browserName + "-four-portrait-fallbacks.png", animations: "disabled" });
  await page.setViewportSize({ width: 1920, height: 1080 });
  await checkFallback();
  if (folder) await page.screenshot({ path: folder + "/" + browserName + "-1920-four-portrait-fallbacks.png", animations: "disabled" });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await field.getByRole("button", { name: "Retry 3D board" }).click();
  await expect(field.locator("[data-avatar-portrait]")).toHaveCount(0);
  const priorCues = await cues();
  fixture.showTurn("C", "beginning", "upkeep", 3);
  fixture.showPriority("C");
  fixture.setAdditionalBoards({ C: seatC, D: { ...seatD, in: 0 } });
  await fixture.publish(null, "active", [], [], []);
  await expect(field.locator('[data-seat-target="D"]')).toHaveCount(0);
  await expect(field.locator('[data-seat-target="C"]')).toHaveAccessibleName(/Active turn, Priority/);
  expect(await cues()).toEqual(priorCues);
  await info.attach("seat-avatar-motion", { contentType: "application/json",
    body: JSON.stringify({ cues: [...new Set(await cues())], idleDrawCalls: idleDraws }) });
});

test("@browser-rules @T14 shares pointer and keyboard targeting between the figure and seat label", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  fixture.setAdditionalBoards({ C: { life: 38, hand_n: 7, lib_n: 91, in: 1 } });
  fixture.showTurn("A", "combat", "declare_attackers");
  const attack: Decision = { id: "avatar-target", kind: "combat.attackers", actor: "A", sim: 0,
    cap: "cap:avatar-target", allow: ["attack"], ctx: { allows_empty_attack: true },
    legal_actions: [{ id: "attack", action: "attack", form: { v: 1, submit_label: "Confirm", fields: [{
      name: "attackers", label: "Combat assignment", control: "assignment_map", required: true, allow_none: true,
      rows: [{ value: "A17", options: [{ value: "B", label: "Seat B" }, { value: "C", label: "Seat C" }] }],
    }] } }],
  };
  await fixture.publish(attack, "active", [], [cueAttacker], []);
  const field = page.getByTestId("meridian-field");
  const pilot = field.locator('[data-seat-target="B"]');
  const card = field.locator('[data-card-ref="A17"]');
  const panel = page.getByTestId("decision-panel");
  await card.press("Enter");
  await expect(pilot).toHaveAccessibleName(/Seat B,.*Eligible combat target/);
  const figure = await pilot.locator('[data-meridian-avatar="B"]').boundingBox();
  const target = await pilot.boundingBox();
  expect(figure && target && target.x <= figure.x && target.y <= figure.y
    && target.x + target.width >= figure.x + figure.width
    && target.y + target.height >= figure.y + figure.height).toBe(true);
  await pilot.locator('[data-meridian-avatar="B"]').click();
  await expect(panel.getByRole("button", { name: "Confirm 1 attacker" })).toBeEnabled();
  await panel.getByRole("button", { name: "No Attacks" }).click();
  await expect.poll(() => fixture.commands.map(c => c.choices)).toEqual([{ attackers: {} }]);
  await fixture.publish({ ...attack, id: "avatar-target-again" }, "active", [], [cueAttacker], []);
  await expect(pilot.locator('[data-avatar-portrait="B"]')).toHaveCount(0);
  await field.locator("canvas").evaluate((node: HTMLCanvasElement) => {
    const loss = node.getContext("webgl2")?.getExtension("WEBGL_lose_context");
    if (loss) loss.loseContext();
    else node.dispatchEvent(new Event("webglcontextlost", { cancelable: true }));
  });
  await expect(field).toHaveAttribute("data-field-renderer", "dom");
  await expect(pilot.locator('[data-avatar-portrait="B"]')).toBeVisible();
  await card.press("Enter");
  await pilot.press("Enter");
  await expect(pilot).toBeFocused();
  expect(fixture.commands).toHaveLength(1);
  await panel.getByRole("button", { name: "Confirm 1 attacker" }).press("Enter");
  await expect.poll(() => fixture.commands.map(command => command.choices)).toEqual([{attackers:{}}, { attackers: { A17: "B" } }]);
});

test("@browser-rules @T17 @T29 queues only confirmed contact and yields to cancellation and motion settings",async({page},info)=>{
  test.skip(process.env.VITE_TABLETOP_CONTACT_ENABLED==="0","Requires the isolated physical contact build.");
  test.setTimeout(240_000);
  await page.clock.install();
  const fixture=await table(page,{autoPass:false},"A","/tabletop");
  await page.setViewportSize({width:1366,height:768});
  const art=Buffer.from("UklGRjQAAABXRUJQVlA4ICgAAABwAQCdASoBAAEAAUAmJaACdAGIQAD+9j/YMttoff/JT/7yv9d2zAAA","base64");
  await page.route(/\/api\/v1\/cards\/[^/]+\/image\?/,r=>r.fulfill({contentType:"image/webp",body:art}));
  const attacker={...cueAttacker,cid:"fixture01",tap:1,k:["Double strike"]};
  const field=page.getByTestId("meridian-field"),canvas=field.locator("canvas").first();
  const send=async(id:string,events:Record<string,JsonValue>[],delta=true)=>{
    fixture.showMotionEvents(events,delta);
    await fixture.publish(cuePriority(id),"active",[],[attacker],[]);
  };
  fixture.showTurn("A","combat","declare_attackers");
  await send("before",[],false);
  await expect(canvas).toHaveAttribute("data-environment",/.+/);
  await field.evaluate(node=>{
    const state=(window as any).evidence={events:[] as any[],draws:0};
    const stage=node.querySelector("canvas")!;
    for(const type of ["meridian-card-contact","meridian-impact-sparks"]){
      stage.addEventListener(type,e=>state.events.push({type,t:performance.now(),...((e as CustomEvent).detail)}));
    }
    for(const method of ["drawArrays","drawElements","drawArraysInstanced","drawElementsInstanced"] as const){
      const original=WebGL2RenderingContext.prototype[method];
      Object.defineProperty(WebGL2RenderingContext.prototype,method,{configurable:true,value:function(...args:any[]){
        if(this.canvas===stage)state.draws++;return Reflect.apply(original,this,args);
      }});
    }
  });
  const proof=()=>page.evaluate(()=>(window as any).evidence);
  const hits=async()=> (await proof()).events.filter((e:any)=>e.type==="meridian-card-contact");
  await send("assigned",[combatHit(10,{code:"combat.damage.assigned"}),combatHit(11,{code:"effect.damage"})]);
  await page.waitForTimeout(570);
  expect(await hits()).toHaveLength(0);
  fixture.showTurn("A","postcombat_main","main");
  // Both server events can arrive in a single packet, even after combat.
  const both=[combatHit(12),combatHit(13,{step:2})];
  // Real time gaps over 400 ms cancel contact intentionally. Step through
  // the active poses so software rendering cannot turn this into a stale cue.
  const frames = async (count: number) => {
    for (let i = 0; i < count; i++) await page.clock.fastForward(60);
  };
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 5_000));
  await send("second-main",both);
  // The paused clock bounds simulated motion. Allow slow software rendering to finish the browser round trip.
  const hitSteps = () => page.evaluate(() => (window as any).evidence.events
    .filter((e: any) => e.type === "meridian-card-contact").map((e: any) => e.step));
  await frames(10);
  await expect.poll(hitSteps).toEqual([1]);
  await expect(page.getByTestId("action-pass")).toBeEnabled();
  await page.getByTestId("action-pass").press("Enter");
  await expect.poll(()=>fixture.commands.map(c=>c.action_id)).toEqual(["pass"]);
  await frames(15);
  await expect.poll(hitSteps).toEqual([1,2]);
  const [first,second]=await hits();
  expect(second.t-first.t).toBeGreaterThan(700);
  await frames(8);
  await page.clock.resume();
  await expect(canvas).toHaveAttribute("data-card-strike","settled");
  await send("unchanged",both);
  await page.waitForTimeout(720);
  expect(await hits()).toHaveLength(2);
  // The visible world can breathe after a strike. Repeating the packet
  // must not replay contact or leave a damage marker active.
  await page.waitForTimeout(900);
  await expect(canvas).toHaveAttribute("data-card-strike","settled");
  await expect(field.locator("[data-combat-cue]")).toHaveCount(0);
  expect(await hits()).toHaveLength(2);

  // One actual hit on a creature with double strike must remain one.
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 5_000));
  await send("one",[combatHit(14)]);
  await frames(18);
  await expect.poll(async()=> (await hits()).length).toBe(3);
  await page.clock.resume();
  await page.waitForTimeout(1030);
  expect(await hits()).toHaveLength(3);
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 5_000));
  await send("stopped-by-source",[combatHit(15)]);
  await frames(3);
  await expect(canvas).toHaveAttribute("data-card-strike","advance");
  const box=(await field.locator('[data-scene-key][data-card-ref="A17"]').boundingBox())!;
  await page.mouse.click(box.x+box.width*.5,box.y+box.height*.5);
  await page.mouse.move(3,4);
  await page.clock.resume();
  await expect(field.locator("[data-contact-under]")).toHaveCount(0);
  await page.waitForTimeout(600);
  expect(await hits()).toHaveLength(3);
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 5_000));
  await send("interrupted",[combatHit(16)]);
  await frames(3);
  await expect(canvas).toHaveAttribute("data-card-strike","advance");
  await page.emulateMedia({reducedMotion:"reduce"});
  // Wait for the media-query change to reach the board before resuming the strike.
  await page.clock.runFor(32);
  await expect(field).toHaveAttribute("data-static-scene","true");
  await page.clock.resume();
  await expect(field.locator("[data-contact-under],[data-card-near]")).toHaveCount(0);
  await send("no-motion",[combatHit(17)]);
  await page.waitForTimeout(800);
  const frozen=(await proof()).draws;
  await page.waitForTimeout(900);
  expect((await proof()).draws).toBe(frozen);
  expect(await hits()).toHaveLength(3);
  await page.emulateMedia({reducedMotion:"no-preference"});
  await send("reset",[combatHit(18)],false);
  await page.waitForTimeout(630);
  expect(await hits()).toHaveLength(3);
  const menu=page.getByTestId("open-game-menu");
  await menu.click();
  await page.getByRole("button",{name:"Table settings",exact:true}).click();
  const settings=page.getByTestId("table-settings");
  if(!await settings.evaluate((e:HTMLDetailsElement)=>e.open))await settings.locator(":scope > summary").click();
  await settings.getByLabel("Combat motion").selectOption("amount");
  await menu.click();
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 5_000));
  await send("amount",[combatHit(19)]);
  await frames(2);
  await expect(field.locator('[data-combat-cue="19/0"]')).toHaveAttribute("data-contact-mode","amount");
  await page.clock.resume();
  await page.waitForTimeout(730);
  expect(await hits()).toHaveLength(3);
  expect(fixture.commands).toHaveLength(1);
  const result=await proof();
  const contacts=result.events.filter((e:any)=>e.type==="meridian-impact-sparks");
  expect(contacts).toHaveLength(3);
  expect(contacts.every((c:any)=>c.error<.1)).toBe(true);
  console.log("Confirmed timing",Math.round(second.t-first.t),"ms, three proven hits, zero reduced-motion idle draws, one pass");
  await info.attach("physical-contact",{contentType:"application/json",body:JSON.stringify(result)});
});

test("@browser-rules @T17 shows walker and battle damage and caps explicitly enabled flights", async ({ page }) => {
  await page.clock.install();
  const contactEnabled = process.env.VITE_TABLETOP_CONTACT_ENABLED !== "0";
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const attackers = Array.from({ length: 4 }, (_, index) => ({
    id: "attacker" + index, cid: "fixture0" + index, n: "Attacker " + index, t: "Creature", p: 3, q: 3,
  }));
  const walker = { id: "walker", cid: "fixturewalker", n: "Defending Walker", t: "Planeswalker", ctr: { loyalty: 3 } };
  const battle = { id: "battle", cid: "fixturebattle", n: "Defending Battle", t: "Battle", ctr: { defense: 4 } };
  const art = Buffer.from("UklGRjQAAABXRUJQVlA4ICgAAABwAQCdASoBAAEAAUAmJaACdAGIQAD+9j/YMttoff/JT/7yv9d2zAAA", "base64");
  await page.route(/\/api\/v1\/cards\/[^/]+\/image\?/, route => route.fulfill({ contentType: "image/webp", body: art }));
  fixture.showTurn("A", "combat", "combat_damage");
  await fixture.publish(cuePriority("waiting-for-contact"), "active", [], attackers, [walker, battle]);
  const canvas = page.getByTestId("meridian-field").locator("canvas");
  await expect(canvas).toHaveAttribute("data-texture-ready", "6");
  await expect(page.getByTestId("meridian-combat-cues")).toHaveCount(1);
  // Measure the cap on a fresh batch. Software rendering can otherwise
  // spend the entire late-contact budget before React commits the frame.
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 5_000));
  await page.evaluate(expected => {
    const witness = window as unknown as { contactBatch?: Array<[string, string, string]> };
    const observer = new MutationObserver(() => {
      const hits = Array.from(document.querySelectorAll<HTMLElement>("[data-combat-cue]"));
      if (hits.length < expected) return;
      observer.disconnect();
      witness.contactBatch = hits.map(node => [node.dataset.contactMode!, node.dataset.damageRecipient!, node.textContent ?? ""]);
      document.querySelector('[data-testid="meridian-field"] canvas')?.dispatchEvent(new Event("webglcontextlost", { cancelable: true }));
    });
    observer.observe(document.body, { childList: true, subtree: true });
  }, contactEnabled ? 4 : 3);
  const targets = [{ kind: "card", ref: "walker" }, { kind: "card", ref: "battle" },
    { kind: "seat", ref: "B" }, { kind: "seat", ref: "B" }, { kind: "seat", ref: "B" }];
  fixture.showMotionEvents([{ id: 43, c: "combat.damage", pub: true, motion: {
    v: 1, kind: "hits", turn: 1, step: 1, firstStrike: false, hits: targets.map((recipient, index) => ({
      recipient, amount: index + 1, source: { kind: "card", ref: attackers[index % 4].id },
    })),
  } }]);
  await fixture.publish(cuePriority("contact"), "active", [], attackers, [walker, battle]);
  await expect.poll(async () => {
    await page.clock.runFor(16);
    return page.evaluate(() => (window as unknown as { contactBatch?: unknown }).contactBatch);
  })
    .toEqual(contactEnabled ? [
      ["flight", "walker", "−1"], ["flight", "battle", "−2"], ["flight", "B", "−3"], ["amount", "B", "−9"],
    ] : [["amount", "walker", "−1"], ["amount", "battle", "−2"], ["amount", "B", "−12"]]);
  await page.clock.resume();
  const field = page.getByTestId("meridian-field");
  await expect(field).toHaveAttribute("data-field-renderer", "dom");
  await expect(page.getByTestId("meridian-combat-cues").locator("[data-combat-cue]")).toHaveCount(0);
  await expect(page.getByTestId("action-pass")).toBeEnabled();
  expect(fixture.commands).toHaveLength(0);
});

test("counterable spells interrupt Pass turn until the player releases the stop", async ({ page }) => {
  await existingGameStops(page, { holdCounterableSpells: true });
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
    target: { command: 20, revision: 20, turn: 3, turn_start: false, seat: "B", active_seat: "B", phase: "precombat_main",
      step: "main", decision: "priority", action: "cast", resolved: [], public_cast: "Tainted Pact" },
    voters: [{ name: "Fixture player", seat: "A" }, { name: "Other player", seat: "B" }], votes: { B: true },
  };
  fixture.pauseBeforeRewindArrives(proposal, false); // A voter can respond without proposal rights.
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

test("@browser-lifecycle @T25 yields full-screen history to a new required choice", async ({ page }) => {
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  await fixture.publish(null);
  const openLog = page.getByTestId("activity-panel").getByRole("button", { name: "Full screen", exact: true });
  await openLog.press("Enter");
  const history = page.getByRole("dialog", { name: "Complete game log", exact: true });
  await expect(history.getByRole("button", { name: "Back to table" })).toBeFocused();

  const choice = modal("name-through-history", [{
    name: "name", label: "Card name", control: "text", required: true,
  }], "name_card");
  await fixture.publish(choice);
  await expect(history).toBeHidden();
  const form = page.getByTestId("contextual-decision");
  const playedName = form.getByTestId("choice-name");
  await expect(playedName).toBeFocused();
  await playedName.fill("Éowyn, Shieldmaiden");

  // Deliberately reviewing history for this already-issued decision does not
  // clear the draft, including after an ordinary refresh of the same choice.
  const dock = page.getByTestId("adaptive-decision");
  await dock.getByRole("button", { name: "Show battlefield", exact: true }).press("Enter");
  await openLog.press("Enter");
  await expect(history).toBeVisible();
  await fixture.publish(choice);
  await expect(history).toBeVisible();
  await history.getByRole("button", { name: "Back to table" }).press("Enter");
  await dock.getByRole("button", { name: "Return to choice", exact: true }).press("Enter");
  await expect(playedName).toHaveValue("Éowyn, Shieldmaiden");
  expect(fixture.commands).toHaveLength(0);
  await form.getByTestId("submit-choice").press("Enter");
  await expect.poll(() => fixture.commands.map(command => command.choices)).toEqual([{ name: "Éowyn, Shieldmaiden" }]);
});

test("@browser-lifecycle @T25 preserves classic history while a required decision arrives", async ({ page }) => {
  const fixture = await table(page, { autoPass: false });
  await fixture.publish(null);
  await expect(page.getByTestId("tabletop-hand")).toHaveCount(0);
  await page.getByTestId("activity-panel").getByRole("button", { name: "Full screen", exact: true }).press("Enter");
  const history = page.getByRole("dialog", { name: "Complete game log", exact: true });
  await expect(history).toBeVisible();

  await fixture.publish(modal("classic-history-name", [{
    name: "name", control: "text", label: "Card name", required: true,
  }], "name_card"));
  await expect(history).toBeVisible();
  expect(fixture.commands).toHaveLength(0);
  await history.getByRole("button", { name: "Back to table" }).press("Enter");
  await expect(page.getByTestId("contextual-decision").getByTestId("choice-name")).toBeVisible();
});

test("@browser-lifecycle @T25 keeps the same search through a rewind vote and resize", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  const cards = [
    { id: "search-1", n: "Swamp", t: "Basic Land — Swamp" },
    { id: "search-2", n: "Island", t: "Basic Land — Island" },
  ];
  const search = modal("search-before-rewind", [{ name: "search_cards", label: "Search results", control: "refs", minimum: 0, maximum: 1,
    options: cards.map(({ id, n }) => ({ label: n, value: id })),
  }], "search_library");
  search.kind = "semantic.search";
  search.ctx = { ...search.ctx, preview_cards: cards, presentation: { title: "Find a land", accept: "Put onto battlefield" } };
  await fixture.publish(search);
  const dock = page.getByTestId("adaptive-decision");
  const form = page.getByRole("form", { name: "Find a land" });
  await form.getByRole("searchbox", { name: "Filter cards by name" }).fill("Island");
  const island = form.getByTestId("choice-search_cards-search-2");
  await island.click();
  await expect(island).toHaveAttribute("aria-pressed", "true");
  await form.getByRole("button", { name: "Review cards", exact: true }).click();
  await expect(dock).toHaveAttribute("data-decision-presentation", "card-review");
  const proposal: RewindProposalState = {
    id: "search-interruption", status: "pending", from_revision: 35, from_turn: 4, proposer: "B",
    target: { command: 20, revision: 20, turn: 3, seat: "B", active_seat: "B", phase: "precombat_main",
      step: "main", decision: "priority", action: "cast", resolved: [] },
    voters: [{ name: "Fixture player", seat: "A" }, { name: "Other player", seat: "B" }], votes: { B: true },
  };
  fixture.pauseBeforeRewindArrives(proposal);
  const vote = page.getByRole("dialog", { name: "Rewind match", exact: true });
  await expect(vote).toBeVisible();
  await expect(form).toBeHidden();
  await expect(page.locator("dialog:modal")).toHaveCount(1);
  await page.setViewportSize({ width: 1920, height: 1080 });
  await vote.getByRole("button", { name: "Decline", exact: true }).click();
  await expect.poll(() => fixture.rewindVotes).toEqual([{ proposal_id: proposal.id, approve: false }]);
  expect(fixture.commands).toHaveLength(0);
  fixture.showRewind({ ...proposal, status: "declined", votes: { A: false, B: true } });
  await vote.getByRole("button", { name: "Close", exact: true }).click();
  await fixture.publish(search, "active");
  await expect(form.getByRole("searchbox", { name: "Filter cards by name" })).toHaveValue("Island");
  await expect(island).toHaveAttribute("aria-pressed", "true");
  await expect(dock).toHaveAttribute("data-decision-presentation", "card-review");
  await form.getByTestId("submit-choice").press("Escape");
  const review = form.getByRole("button", { name: "Review cards", exact: true });
  await expect(review).toBeFocused();
  await review.press("Enter");
  await expect(form.getByTestId("submit-choice")).toBeInViewport();
  await form.getByTestId("submit-choice").press("Enter");
  await expect.poll(() => fixture.commands.map(command => command.choices)).toEqual([{ search_cards: ["search-2"] }]);

  fixture.restoreRewind({ ...proposal, id: "restored-search", status: "complete", timeline_id: "restored-search" });
  await fixture.publish(search, "paused");
  await expect(form).toBeHidden();
  await fixture.publish(search, "active");
  await expect(dock).toHaveAttribute("data-decision-presentation", "wide-dock");
  await expect(form.getByRole("searchbox", { name: "Filter cards by name" })).toHaveValue("");
  await expect(island).toHaveAttribute("aria-pressed", "false");
  expect(fixture.commands).toHaveLength(1);
});

test("@browser-lifecycle @T25 retains an equivalent cast offer and drops a changed cost choice", async ({ page }) => {
  const fixture = await table(page, {}, "A", "/tabletop");
  const hand = [{ id: "A17", n: "Fireball", t: "Sorcery" }];
  const choice = (maximum: number): Decision => ({
    id: "stable-cast-offer", kind: "priority", actor: "A", sim: 0, allow: ["cast", "pass"], cap: "cap:stable-cast-offer", ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }, {
      id: "cast:A17", action: "cast", card: "A17", label: "Cast Fireball", from: "hand",
      form: { v: 1, submit_label: "Cast spell", fields: [
        { name: "x", control: "integer", label: "X", minimum: 2, maximum, required: true },
      ] },
    }],
  });
  await fixture.publish(choice(6), "active", [], [], undefined, hand);
  const spell = page.getByTestId("tabletop-hand").getByRole("button", { name: /^Fireball, A · Hand/ });
  await spell.press("Enter");
  const draft = page.getByTestId("choice-dialog");
  const amount = draft.getByTestId("choice-x");
  await amount.fill("4");
  await page.getByRole("button", { name: "Rewind", exact: true }).click();
  const rewind = page.getByRole("dialog", { name: "Rewind match", exact: true });
  await expect(rewind).toBeVisible();
  const dock = page.getByTestId("adaptive-decision");
  await expect(dock.locator(":scope > dialog")).toHaveAttribute("inert", "");
  await fixture.publish(choice(6), "active", [], [], undefined, hand);
  await rewind.getByRole("button", { name: "Close", exact: true }).click();
  await expect(dock.locator(":scope > dialog")).not.toHaveAttribute("inert", "");
  await expect(amount).toHaveValue("4");
  expect(fixture.commands).toHaveLength(0);

  await fixture.publish(choice(3), "active", [], [], undefined, hand);
  await expect(draft).toHaveCount(0);
  await spell.press("Enter");
  await expect(amount).toHaveValue("2");
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T25 discards a parked cast when the spell ceases to be visible", async ({ page }) => {
  const fixture = await table(page, { autoMana: true, autoPass: false }, "A", "/tabletop");
  const hand = [{ id: "A17", n: "Private Fireball", t: "Sorcery" }];
  const pass = { id: "pass", action: "pass" };
  const cast = { id: "cast:A17", action: "cast", card: "A17", label: "Cast Private Fireball", from: "hand",
    form: { v: 1, submit_label: "Cast spell", fields: [
      { name: "x", control: "integer", label: "X", minimum: 2, maximum: 6, required: true },
    ] },
  };
  const window = (id: string, actions: LegalAction[]): Decision => ({
    id, kind: "priority", actor: "A", sim: 0, allow: actions.map(action => action.action), cap: "cap:" + id, ctx: {},
    legal_actions: actions,
  });
  const onOffer = (id: string) => window(id, [pass, cast]);
  await fixture.publish(onOffer("parked-cast"), "active", [], [], undefined, hand);
  await page.getByTestId("tabletop-hand").getByRole("button", { name: /^Private Fireball, A · Hand/ }).press("Enter");
  const choice = page.getByTestId("choice-dialog");
  await choice.getByTestId("choice-x").fill("4");
  await choice.getByRole("button", { name: "Use manual mana" }).press("Enter");
  const parked = page.locator(".manual-cast-draft");
  const resume = parked.getByRole("button", { name: "Resume cast" });
  await expect(resume).toBeEnabled();
  await expect(parked).toContainText("Private Fireball");

  await fixture.publish(window("during-payment", [pass]), "active", [], [], undefined, hand);
  await expect(resume).toBeDisabled();
  await expect(parked).toContainText("Private Fireball");
  await fixture.publish(window("visibility-lost", [pass]), "active");
  await expect(parked).toHaveCount(0);
  await expect(page.getByText("Cast Private Fireball", { exact: true })).toHaveCount(0);
  await expect(page.getByTestId("action-pass")).toBeEnabled();

  await fixture.publish(onOffer("new-cast"), "active", [], [], undefined, hand);
  await expect(parked).toHaveCount(0);
  await page.getByTestId("tabletop-hand").getByRole("button", { name: /^Private Fireball, A · Hand/ }).press("Enter");
  await expect(choice.getByTestId("choice-x")).toHaveValue("2");
  expect(fixture.commands).toHaveLength(0);
});

for (const failure of ["before", "after"]) test(
  "@browser-lifecycle @T25 clears command recovery when transport fails " + failure + " the pilot becomes a spectator", async ({ page }) => {
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const turn: Decision = {
    id: "before-spectating", kind: "priority", actor: "A", sim: 0, allow: ["pass"], cap: "cap:before-spectating", ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }],
  };
  let release: () => void = () => {};
  const held = new Promise<void>(resolve => { release = resolve; });
  const commandPath = "/api/v1/games/" + gameId + "/commands";
  await page.route("**" + commandPath, async route => {
    await held;
    await route.abort("connectionreset");
  });
  try {
    await fixture.publish(turn);
    const sent = page.waitForRequest(request => request.url().endsWith(commandPath));
    await page.getByTestId("action-pass").press("Enter");
    await sent;
    const failed = page.waitForEvent("requestfailed", request => request.url().endsWith(commandPath));
    if (failure === "before") {
      release();
      await failed;
      await expect(page.getByTestId("command-retry")).toBeVisible();
    }
    fixture.watchAsConceded(true);
    await fixture.publish(null);
    await expect(page.getByTestId("watch-mode")).toBeVisible();
    release();
    await failed;
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    await expect(page.getByTestId("command-retry")).toHaveCount(0);
    await expect(page.getByText("Delivery is uncertain. Retry the same move to recover its result.", { exact: true })).toHaveCount(0);
  } finally {
    release();
  }
});

test("@browser-lifecycle @T25 preserves a creature type until the issued options change", async ({ page }) => {
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const offered = (types: string[]) => {
    const entries = types.map(type => ({ value: "A87:" + type.toLowerCase(), label: type }));
    const choice = modal("enter-creature-type", [{ name: "replacement", label: "Creature type", control: "select",
      required: true, options: entries,
    }], "");
    choice.kind = "replacement.order";
    choice.ctx = { prompt: "Choose a creature type.", entry_creature_types: Object.fromEntries(
      entries.map(({ value, label }) => [value, { label, preferred: label === "Elf" }]),
    ) };
    return choice;
  };
  const initial = offered(["Brushwagg", "Elf"]);
  await fixture.publish(initial);
  const form = page.getByTestId("contextual-decision");
  const filter = form.getByRole("searchbox", { name: "Search all creature types" });
  const confirm = form.getByTestId("submit-choice");
  await filter.fill("Brush");
  await form.getByRole("radio", { name: "Brushwagg" }).check();
  await fixture.publish(initial, "paused");
  await expect(form).toBeHidden();
  await page.setViewportSize({ width: 1920, height: 1080 });
  await fixture.publish(initial);
  await expect(filter).toHaveValue("Brush");
  await expect(form.getByRole("radio", { name: "Brushwagg" })).toBeChecked();
  expect(fixture.commands).toHaveLength(0);

  await fixture.publish(offered(["Elf", "Goblin"]));
  await expect(form.getByRole("radio", { name: "Brushwagg" })).toHaveCount(0);
  await confirm.click();
  await expect(form.getByRole("alert")).toContainText("Creature type is required");
  expect(fixture.commands).toHaveLength(0);
  await filter.clear();
  await form.getByRole("radio", { name: "Elf" }).check();
  await confirm.click();
  await expect.poll(() => fixture.commands.map(command => command.choices)).toEqual([{ replacement: "A87:elf" }]);
});

test("@browser-lifecycle @T25 preserves an intentional zero-target cast across a pause", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const hand = [{ id: "A50", n: "Mindbreak Trap", t: "Instant" }];
  const stack = [{ id: "S2", kind: "spell", ctl: "B", label: "Targetable spell" }];
  const decision: Decision = {
    id: "optional-zero", kind: "priority", actor: "A", sim: 0, allow: ["cast", "pass"], cap: "cap:optional-zero", ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }, { id: "cast:A50", action: "cast", card: "A50", from: "hand", label: "Cast Mindbreak Trap",
      form: { v: 1, fields: [{ name: "targets", label: "Targets", control: "targets", required: true, schema: {
        groups: [{ id: "target_0", min: 0, max: 1, distinct: true, categories: ["spell"], legal_refs: ["S2"] }],
      } }] },
    }],
  };
  await fixture.publish(decision, "active", stack, [], [], hand);
  await page.getByTestId("tabletop-hand").getByRole("button", { name: /^Mindbreak Trap, A · Hand/ }).press("Enter");
  const draft = page.getByTestId("public-action-draft");
  await draft.getByRole("button", { name: "Choose from list" }).click();
  const target = page.getByRole("checkbox", { name: /Targetable spell/ });
  await target.check();
  await target.uncheck();
  await expect(draft.getByTestId("optional-target-status")).toContainText("0 selected");
  await fixture.publish(decision, "paused", stack, [], [], hand);
  await expect(draft).toBeHidden();
  expect(fixture.commands).toHaveLength(0);

  await page.setViewportSize({ width: 1920, height: 1080 });
  await fixture.publish(decision, "active", stack, [], [], hand);
  await expect(draft.getByTestId("optional-target-status")).toContainText("0 selected");
  await expect(target).not.toBeChecked();
  expect(fixture.commands).toHaveLength(0);
  await draft.getByRole("button", { name: "Cast with no targets", exact: true }).press("Enter");
  await expect.poll(() => fixture.commands.map(({ action_id, choices }) => ({ action_id, choices })))
    .toEqual([{ action_id: "cast:A50", choices: { targets: { target_0: [] } } }]);
});

test("@browser-lifecycle @T25 preserves replacement selection and redacts unavailable sources on recovery", async ({ page }) => {
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const choices = [
    { id: "tapped", label: "A27: enter tapped", source: "A27" },
    { id: "untapped", label: "A77: enter untapped", source: "A77" },
    { id: "hidden", label: "B91: enter tapped", source: "B91" },
  ];
  const decision = modal("replacement-recovery", [{ name: "replacement", label: "Replacement", control: "select", required: true,
    options: choices.map(({ id, label }) => ({ value: id, label })),
  }], "");
  decision.kind = "replacement.order";
  decision.ctx = { options: choices, prompt: "Choose the next replacement effect." };
  const hand = [{ id: "A27", n: "Temple Garden", t: "Land" }];
  const board = [{ id: "A77", n: "Spelunking", t: "Enchantment" }];
  await fixture.publish(decision, "active", [], board, [], hand);
  const form = page.getByTestId("contextual-decision");
  const replacement = form.getByRole("combobox", { name: "Replacement" });
  await replacement.selectOption("untapped");
  const dock = page.getByTestId("adaptive-decision");
  await dock.getByRole("button", { name: "Show battlefield", exact: true }).click();
  await expect(dock).toHaveAttribute("data-decision-presentation", "collapsed-dock");

  await fixture.publish(decision, "paused", [], board, [], hand);
  await expect(form).toBeHidden();
  await page.setViewportSize({ width: 1366, height: 768 });
  await fixture.publish(decision, "active", [], board, [], hand);
  await expect(dock).toHaveAttribute("data-decision-presentation", "collapsed-dock");
  await dock.getByRole("button", { name: "Return to choice", exact: true }).click();
  await expect(replacement).toHaveValue("untapped");
  await expect(replacement.getByRole("option")).toHaveText([
    "Temple Garden: enter tapped", "Spelunking: enter untapped", "Unrevealed source: enter tapped",
  ]);
  expect(fixture.commands).toHaveLength(0);
  await form.getByTestId("submit-choice").press("Enter");
  await expect.poll(() => fixture.commands.map(command => command.choices)).toEqual([{ replacement: "untapped" }]);
});

test("@browser-lifecycle @T25 keeps an unfinished cost and its error through a pause", async ({ page }) => {
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const board = [{ id: "A17", n: "First creature", t: "Creature" }, { id: "A18", n: "Second creature", t: "Creature" }];
  const decision = modal("quantity-cost-recovery", [{
    name: "counters", label: "Remove counters", control: "quantity_map", required: true,
    exact_total: 3, minimum_each: 1, maximum_each: 3, options: board.map(({ id, n }) => ({ value: id, label: n })),
  }], "pay_counter_cost");
  await fixture.publish(decision, "active", [], board);
  const form = page.getByTestId("contextual-decision");
  const confirm = form.getByTestId("submit-choice");
  const counter = form.getByRole("spinbutton", { name: "First creature", exact: true });
  await counter.fill("2");
  await confirm.click();
  await expect(form.getByRole("alert")).toContainText("Remove counters requires a total of 3");
  await fixture.publish(decision, "paused", [], board);
  await expect(form).toBeHidden();
  await page.setViewportSize({ width: 1366, height: 768 });
  await fixture.publish(decision, "active", [], board);
  await expect(counter).toHaveValue("2");
  await expect(form.getByRole("alert")).toContainText("Remove counters requires a total of 3");
  expect(fixture.commands).toHaveLength(0);

  await form.getByRole("button", { name: "Increase Second creature", exact: true }).click();
  await expect(form.getByRole("alert")).toHaveCount(0);
  await expect(form.getByRole("status")).toContainText("3 of 3 assigned");
  await confirm.press("Enter");
  await expect.poll(() => fixture.commands.map(command => command.choices))
    .toEqual([{ counters: { A17: 2, A18: 1 } }]);
});

const lookedAtCards = [
  { id: "A17", n: "First looked-at card", t: "Land" }, { id: "A18", n: "Second looked-at card", t: "Land" },
  { id: "A19", n: "Third looked-at card", t: "Land" },
];
const recoveryCases: {
  label: string;
  operation: string;
  field: Record<string, JsonValue>;
  previews?: Record<string, JsonValue>[];
  stage: (form: Locator) => Promise<void>;
  expected: JsonValue;
}[] = [
  {
    label: "ordered private piles", operation: "scry", previews: lookedAtCards,
    field: { name: "cards", control: "ordered_partition", label: "Cards", required: true,
      options: lookedAtCards.map(card => ({ value: card.id, label: card.n })),
      partitions: {
        top: { label: "Top of library", order: "top_to_bottom" },
        bottom: { label: "Bottom of library", order: "bottom_to_top" },
      } },
    async stage(form) {
      await form.getByTestId("choice-cards-A18").selectOption("bottom");
      await form.getByRole("button", { name: "Move Third looked-at card, item 2 of 2, earlier in Top of library" }).press("Enter");
    },
    expected: { cards: { top: ["A19", "A17"], bottom: ["A18"] } },
  },
  {
    label: "split mana colors", operation: "choose_mana",
    field: { name: "mana_output", control: "mana_modes", label: "Mana", required: true,
      allowed_colors: ["G", "U"], total: 3, single_color: false, default: { G: 3 } },
    async stage(form) {
      await form.getByLabel("G mana to add", { exact: true }).fill("1");
      await form.getByLabel("U mana to add", { exact: true }).fill("2");
    },
    expected: { mana_output: { G: 1, U: 2 } },
  },
  {
    label: "copied target slots", operation: "choose_copy_targets",
    field: { name: "copy_targets", control: "copy_targets", label: "Targets for copy", required: true,
      copy_count: 1, may_retain_each_default: true,
      copies: [{ default_targets: ["A17", "A18"], default_target_groups: { target: ["A17", "A18"] },
        target_schema: { groups: [{ id: "target", min: 2, max: 2, legal_refs: ["A17", "A19"] }] } }] },
    async stage(form) {
      await form.getByTestId("choice-copy-0-slot-1").selectOption("A19");
    },
    expected: { copy_targets: [[{ retain: 0 }, { group: "target", ref: "A19" }]] },
  },
  {
    label: "a card name with an accent", operation: "name_card",
    field: { name: "name", control: "text", label: "Card name", required: true, max_length: 128 },
    async stage(form) {
      await form.getByTestId("choice-name").fill("Éowyn, Shieldmaiden");
    },
    expected: { name: "Éowyn, Shieldmaiden" },
  },
  {
    label: "a declared number", operation: "choose_number",
    field: { name: "number", control: "integer", label: "Choose a number", required: true, minimum: 0, maximum: 10 },
    async stage(form) {
      await form.getByRole("spinbutton", { name: "Choose a number", exact: true }).fill("7");
    },
    expected: { number: 7 },
  },
  {
    label: "an explicit no", operation: "choose_yes_no",
    field: { name: "choice", control: "boolean", label: "Apply this effect", required: true, legal_values: [true, false] },
    async stage(form) {
      await form.getByRole("radio", { name: "No", exact: true }).check();
    },
    expected: { choice: false },
  },
  {
    label: "a separate choice for each permanent", operation: "choose_permanent_actions",
    field: { name: "choices", control: "object_map", label: "Choices for each permanent", required: true, minimum: 2,
      keys: ["A17", "A18"], options: [{ value: "keep", label: "Keep" }, { value: "sacrifice", label: "Sacrifice" }] },
    async stage(form) {
      await form.getByRole("combobox", { name: "First looked-at card", exact: true }).selectOption("keep");
      await form.getByRole("combobox", { name: "Second looked-at card", exact: true }).selectOption("sacrifice");
    },
    expected: { choices: { A17: "keep", A18: "sacrifice" } },
  },
];

for (const scenario of recoveryCases) test("@browser-lifecycle @T25 preserves " + scenario.label + " through pause and resize", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const issued = modal("scoped-form-recovery", [scenario.field], scenario.operation);
  if (scenario.previews) issued.ctx.preview_cards = scenario.previews;
  await fixture.publish(issued, "active", [], scenario.previews ? [] : lookedAtCards);
  const form = page.getByTestId("contextual-decision");
  await scenario.stage(form);
  expect(fixture.commands).toHaveLength(0);

  await fixture.publish(issued, "paused", [], scenario.previews ? [] : lookedAtCards);
  await expect(page.getByTestId("paused-decision")).toBeVisible();
  await expect(form).toBeHidden();
  await expect(form).toHaveAttribute("inert", "");
  await page.setViewportSize({ width: 960, height: 650 });
  expect(fixture.commands).toHaveLength(0);

  await fixture.publish(issued, "active", [], scenario.previews ? [] : lookedAtCards);
  await expect(form).toBeVisible();
  const confirm = form.getByTestId("submit-choice");
  await expect(confirm).toBeEnabled();
  await confirm.press("Enter");
  await expect.poll(() => fixture.commands.map(command => command.choices)).toEqual([scenario.expected]);
});

test("@browser-lifecycle @T25 clears a pending concession when a rewind vote interrupts it", async ({ page }) => {
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const turn: Decision = { id: "concession-window", kind: "priority", actor: "A", sim: 0, cap: "cap:concession-window",
    allow: ["concede", "pass"], ctx: {}, legal_actions: [
      { id: "pass", action: "pass" },
      { id: "concede", action: "concede", form: { v: 1, fields: [], submit_label: "Concede game" } },
    ] };
  await fixture.publish(turn);
  await page.getByTestId("open-game-menu").press("Enter");
  await page.getByTestId("action-concede").press("Enter");
  const concession = page.getByTestId("choice-dialog");
  await expect(concession).toBeVisible();
  const proposal: RewindProposalState = {
    id: "concession-interruption", status: "pending", from_revision: 35, from_turn: 4, proposer: "B",
    target: { command: 20, revision: 20, turn: 3, seat: "B", active_seat: "B", phase: "precombat_main",
      step: "main", decision: "priority", action: "cast", resolved: [] },
    voters: [{ name: "Fixture player", seat: "A" }, { name: "Other player", seat: "B" }], votes: { B: true },
  };
  fixture.pauseBeforeRewindArrives(proposal);
  const vote = page.getByRole("dialog", { name: "Rewind match", exact: true });
  await expect(vote).toBeVisible();
  await vote.getByRole("button", { name: "Close", exact: true }).press("Escape");
  await expect(vote).toBeHidden();
  await expect(concession).toHaveCount(0);
  expect(fixture.commands).toHaveLength(0);
  expect(fixture.rewindVotes).toHaveLength(0);
  fixture.showRewind({ ...proposal, status: "declined", votes: { A: false, B: true } });
  await fixture.publish(turn, "active");
  await expect(page.getByTestId("action-pass")).toBeVisible();
  await expect(concession).toHaveCount(0);
});

test("@browser-lifecycle @T25 blocks unsupported choices and clears private discard when seat access ends", async ({ page }) => {
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const unsupported = modal("unsupported-choice", [
    { name: "future", label: "Future choice", control: "future_control", required: true },
  ], "test_required_control");
  await fixture.publish(unsupported);
  const form = page.getByTestId("contextual-decision");
  await expect(form.getByRole("alert")).toContainText("Update Null Priority to complete Future choice");
  await expect(form.getByTestId("submit-choice")).toBeDisabled();
  expect(fixture.commands).toHaveLength(0);

  const hand = [{ id: "A18", n: "Private chord", t: "Sorcery" }, { id: "A19", n: "Second private card", t: "Instant" }];
  const discard = modal("private-discard", [{ name: "cards", label: "Discard a card", control: "refs",
    minimum: 1, maximum: 1, required: true, options: hand.map(({ id, n }) => ({ value: id, label: n })),
  }], "discard");
  discard.kind = "cleanup.discard";
  await fixture.publish(discard, "active", [], [], undefined, hand);
  const privateCard = form.getByTestId("choice-cards-A18");
  await privateCard.click();
  await expect(privateCard).toHaveAttribute("aria-pressed", "true");
  await expect(privateCard.getByRole("article")).toContainText("Private chord");

  fixture.watchAsConceded(true);
  await fixture.publish(null, "active");
  await expect(page.getByTestId("watch-mode")).toBeVisible();
  await expect(form).toHaveCount(0);
  await expect(page.getByText("Private chord", { exact: true })).toHaveCount(0);
  expect(fixture.commands).toHaveLength(0);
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

test("@T13 a completed rewind automatically returns the watching player to their paused seat", async ({ page }) => {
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

test("@T08 crowded creatures with an attachment leave every card accessible after resizing", async ({ page }) => {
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
  const sizes = [[1678, 1020], [1412, 900], [1190, 808], [940, 660], [670, 550]];
  if (await page.locator(".game-shell[data-tabletop]").count()) {
    const field = page.getByTestId("meridian-field");
    await expect(field).toHaveAttribute("data-field-renderer", "webgl");
    const seat = page.getByTestId("player-B");
    const lane = seat.getByRole("group", {name:"Creatures", exact:true});
    const picker = lane.getByRole("combobox", {name:"Creatures page"});
    for (const [width,height] of sizes) {
      await page.setViewportSize({width,height});
      await expect(page.locator("[data-compact-table]")).toHaveCount(width<1200?1:0);
      await expect(lane).toBeVisible();
      const seen=new Set<string>();
      const count = Math.max(1, await picker.locator("option").count());
      for (let i=0; i<count; i++) {
        if (count>1) await picker.selectOption(String(i));
        const faces = lane.locator("[data-scene-key][data-card-ref]");
        await expect(faces.first()).toBeInViewport({ratio:.99});
        for (const face of await faces.all()) {
          const id=await face.getAttribute("data-card-ref");
          await expect(face).toBeInViewport({ratio:.99});
          if (id==="B30") {
            await expect(face).toHaveAttribute("data-attachment-host","B7");
          } else {
            await expect(face.locator("[data-power-toughness]")).toBeInViewport({ratio:.99});
          }
          seen.add(id!);
        }
      }
      expect([...seen].sort(), "All creatures and the attachment at "+width).toEqual(
        [...creatures.map((_,i)=>"B"+(i+1)), "B30"].sort());
    }
    expect(fixture.commands).toHaveLength(0);
    return;
  }
  // The dual-renderer test build still exercises the original root route.
  await page.getByRole("button", { name: "Seat B", exact: true }).click();
  const group = page.getByTestId("player-B").getByRole("group", { name: "Creatures", exact: true });
  const track = group.locator("[data-packed-battlefield]");
  const recruiter = track.getByRole("button", { name: "Inspect Imperial Recruiter", exact: true });
  for (const [width, height] of sizes) {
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

test("@browser-lifecycle @T18 @T26 keeps every phase and combat stop readable on a phone", async ({ page }, info) => {
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  await fixture.publish({
    id: "stops", actor: "A", kind: "priority", sim: 0, allow: ["pass"], cap: "phase-stops",
    ctx: {}, legal_actions: [{ id: "pass", action: "pass" }],
  }, "active", [], [], []);
  const pass = page.getByTestId("action-pass");
  const rail = page.getByTestId("phase-rail");
  const combat = rail.getByRole("button", { name: "Combat", exact: true });
  const popup = page.getByTestId("meridian-phase-stops");
  const button = popup.getByRole("group", { name: "After blockers" }).getByRole("button", { name: "Every" });
  for (const width of [1366, 390, 360]) {
    await page.setViewportSize({ width, height: width === 1366 ? 768 : 844 });
    await expect(rail.getByRole("button")).toHaveCount(6);
    await expect(pass).toBeEnabled();
    await expect(pass).toBeInViewport({ ratio: .99 });
    await expect(rail.getByRole("button", { name: "End", exact: true })).toBeInViewport({ ratio: .99 });
    await combat.click();
    await expect(popup).toBeInViewport({ ratio: .99 });
    await expect(combat).toHaveAttribute("aria-expanded", "true");
    await expect(combat).toHaveCSS("color", "rgb(27, 41, 47)");
    await expect(combat).toHaveCSS("background-color", "rgb(237, 200, 139)");
    await expect(popup.locator("[data-seat], [aria-pressed]")).toHaveCount(15);
    if (width < 600) {
      const clipped = await popup.getByRole("button").evaluateAll(nodes => nodes.filter(node => {
        const bounds = node.getBoundingClientRect();
        return bounds.x < 0 || bounds.right > innerWidth || bounds.width < 44 || bounds.height < 44;
      }).map(node => node.textContent));
      expect(clipped).toEqual([]);
    }
    await button.hover();
    await expect(pass).toBeInViewport({ ratio: .99 });
    await captureChoiceDock(page, info.project.name + "-phase-stops-" + width);
    if (width === 390) await expect(button).toBeEnabled();
    await page.keyboard.press("Escape");
    await expect(combat).toBeFocused();
    await expect(popup).toHaveCount(0);
    await expect(rail.getByRole("button", { name: "End", exact: true })).toBeInViewport({ ratio: .99 });
  }
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-rules @T26 Meridian starts passing on a new phase stop and lets the player cancel", async ({ page }) => {
  test.slow();
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const hud = page.locator("[data-meridian-turn]");
  const phase = hud.getByRole("button", { name: "Combat", exact: true });
  const picker = hud.getByTestId("meridian-phase-stops");
  const next = picker.getByRole("button", { name: "Pass to Combat" });
  const offer: Decision = {
    id: "on-turn", kind: "priority", actor: "A", sim: 0, allow: ["pass"], cap: "example", ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }],
  };
  await fixture.publish(offer);
  await hud.locator("[data-priority-stops]").click();
  await expect(page.locator(".loop-controls")).toHaveCount(0);
  const controls = hud.locator("details.priority-controls");
  await expect(controls).toHaveJSProperty("open", true);
  await page.keyboard.press("Escape");
  await expect(controls).toHaveJSProperty("open", false);
  await expect(hud.locator("[data-priority-stops]")).toBeFocused();
  await hud.locator("[data-priority-stops]").click();
  await expect(controls).toHaveJSProperty("open", true);
  await phase.click();
  await expect(controls).toHaveJSProperty("open", false);
  await expect(next).toBeEnabled();
  const b = picker.getByRole("group", { name: "After blockers" }).getByRole("button", { name: "B", exact: true });
  await b.click();
  await expect(b).toHaveAttribute("aria-pressed", "true");
  await expect.poll(() => fixture.commands.length).toBe(1);
  await page.keyboard.press("Escape");
  await page.getByRole("button", {name:/Until Seat B.*Cancel/}).click();
  await fixture.publish({ ...offer, id: "respond" }, "active", [{ id: "S5", kind: "spell", n: "Sol Ring", ctl: "B" }]);
  await phase.click();
  await expect(next).toHaveCount(0);
  await page.keyboard.press("Escape");
  await fixture.publish({ ...offer, id: "clear" });
  await phase.click();
  await next.click();
  await expect.poll(() => fixture.commands.map(row => row.action_id)).toEqual(["pass", "pass"]);
});

test("@browser-lifecycle @T22 shows an upright lore numeral and retains an exact accessible count", async ({ page }) => {
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const saga = { id: "A76", n: "Urza's Saga", t: "Enchantment Land — Urza's Saga" };
  for (const [lore, value] of [[1, "I"], [2, "II"], [3, "III"], [12, "12"]] as const) {
    await fixture.publish(null, "active", [], [{ ...saga, tap: lore === 2, ctr: { lore } }], []);
    const card = page.locator('[data-scene-key="A76"]');
    await expect(card.locator('[data-battlefield-counter="lore"]')).toHaveText(value);
    await expect(card).toHaveAccessibleDescription(new RegExp(lore + " lore counter"));
  }
});

test("@browser-lifecycle @T18 compact spectator switches all seats without displacing the board or log", async ({page}) => {
  // Keep a real textured environment while avoiding a different workload for each map rotation.
  await page.addInitScript(id => localStorage.setItem("np:tabletop:v1:" + id,
    JSON.stringify({ environment: "voyage" })), guestId);
  // Five WebGL resizes, each followed by three viewpoint changes.
  test.setTimeout(300_000);
  await page.setViewportSize({ width: 390, height: 844 });
  const fixture = await table(page, { autoPass: false }, "C", "/tabletop");
  fixture.watchAsConceded(true);
  fixture.setLocalZones({ in: 1, hand_n: 6, lib_n: 91 });
  const land = { id: "C20", n: "Urza's Saga", t: "Enchantment Land", tapped: true, ctr: { lore: 1 } };
  const spell = { id: "S5", n: "Shadowspear", t: "Artifact", cid: "8b27326f", kind: "spell", ctl: "C", label: "Shadowspear" };
  fixture.setAdditionalBoards({ C: { life: 40, in: 1, hand_n: 6, bf: [land], lib_n: 91 },
    D: { life: 40, in: 1, hand_n: 5, bf: [], lib_n: 90 } });
  const publish = (stack: typeof spell[]) => fixture.publish(null, "active", stack, [], []);
  await publish([]);
  const view = page.getByRole("combobox", { name: "Board view" });
  const field = page.getByTestId("meridian-field");
  const zones = field.locator("[data-zone-well]");
  const button = page.locator('[data-compact-seat="C"]');
  const log = page.locator('[data-meridian-narrow-controls] button[aria-label="Activity and stack"]');
  const landCard = field.locator('[data-card-ref="C20"]');
  await expect(field.locator("canvas")).toHaveAttribute("data-environment", "voyage");
  await expect(page.getByTestId("watch-mode")).toBeVisible();
  await expect(page.getByTestId("table-bottom-dock")).toBeHidden();
  for (const [width, height] of [[390,844],[320,568],[568,320],[844,390],[768,1024]]) {
    await page.setViewportSize({width, height});
    await expect(view).toHaveValue("");
    await expect(zones).toHaveCount(16);
    await expect.poll(() => field.evaluate((el, [width,height]) => {
      const rect = el.getBoundingClientRect();
      const nodes = [...el.querySelectorAll("[data-zone-well], [data-card-ref], [data-meridian-plinth]")];
      return Math.abs(rect.width-width)<2 && rect.bottom<=height+1 && nodes.every(n => {
        const b=n.getBoundingClientRect();
        return b.width>10 && b.left>=-1 && b.top>=rect.top-1 && b.right<=width+1 && b.bottom<=height+1;
      });
    }, [width,height])).toBe(true);
    const position=await landCard.boundingBox();
    fixture.showMotionEvents([{id:width,c:"stack.cast",a:"C",pub:true,motion:{v:1,kind:"stack",ref:"S5"}}]);
    await publish([spell]);
    const ribbon=page.locator("[data-compact-stack]");
    await expect(ribbon).toContainText("Shadowspear");
    await expect(ribbon).toBeInViewport({ratio:.99});
    await expect.poll(()=>landCard.boundingBox()).toEqual(position);
    if (width===768) {
      await page.getByRole("button", {name:/^Game volume,/}).hover();
      const slider=page.locator("[data-meridian-volume]").getByRole("slider",{name:"Master volume"});
      await expect(slider).toBeVisible();
      expect((await slider.boundingBox())!.y+(await slider.boundingBox())!.height).toBeLessThanOrEqual((await log.boundingBox())!.y);
    }
    await log.click({ timeout: 15_000 });
    await expect(page.getByTestId("stack-panel").locator('[data-stack-ref="S5"]')).toBeInViewport({ratio:.97});
    await log.click();
    if (width === 390 || width === 568) {
      const pending = field.locator('[data-tableau-ref="S5"]');
      await expect(pending).toBeVisible();
      await expect(pending).not.toHaveAttribute("data-flight-ref", "S5");
      const held = await pending.boundingBox();
      await view.selectOption("B");
      await expect(pending).toHaveCount(0);
      await expect(ribbon).toContainText("Shadowspear");
      await view.selectOption("C");
      await expect(pending).toBeVisible();
      await expect(pending).not.toHaveAttribute("data-flight-ref", "S5");
      await view.selectOption("");
      await expect.poll(() => pending.boundingBox()).toEqual(held);
    }
    await publish([]);
    await expect(ribbon).toHaveCount(0);
    await button.click();
    await expect(view).toHaveValue("C");
    await expect(zones).toHaveCount(4);
    await expect(field.locator("section[data-seat]")).toHaveCount(1);
    await expect(landCard).toBeInViewport({ratio:.99});
    await expect.poll(async () => (await landCard.boundingBox())?.height ?? 0).toBeGreaterThan(24);
    await view.selectOption("B");
    await expect(page.locator('[data-compact-seat="B"]')).toHaveAttribute("aria-pressed","true");
    await expect(landCard).toHaveCount(0);
    await button.click();
    await button.click();
    await expect(view).toHaveValue("");
    await expect(zones).toHaveCount(16);
    if (width === 390) {
      // The first complete stack/viewpoint cycle exercises a themed board.
      // Resize the same spectator session on quiet felt for the rest.
      const menu = page.getByTestId("open-game-menu");
      await menu.press("Enter");
      await page.getByRole("button", {name:"Table settings", exact:true}).press("Enter");
      const settings = page.getByTestId("table-settings");
      await settings.locator(":scope > summary").press("Enter");
      await settings.getByLabel("Table environment").selectOption("quiet");
      await menu.press("Enter");
      await expect(field.locator("canvas")).not.toHaveAttribute("data-environment", "voyage");
      await expect(field).toHaveAttribute("data-field-renderer", "webgl");
    }
  }
  await expect(page.getByTestId("tabletop-hand")).toHaveCount(0);
  expect(fixture.commands).toEqual([]);
});

test("@browser-lifecycle @T18 Meridian puts spectator status beside the board view selector on desktop", async ({ page }) => {
  await page.setViewportSize({ width: 1680, height: 1050 });
  const fixture = await table(page, { autoPass: false }, "B", "/tabletop");
  fixture.watchAsConceded(true);
  await fixture.publish(null, "active", [], [], []);
  const controls = page.locator(".meridian-board-controls");
  await expect(controls.getByTestId("watch-mode")).toBeVisible();
  await expect(page.getByTestId("table-bottom-dock")).toBeHidden();
  const boardView = controls.getByRole("combobox", { name: "Board view" });
  for (const [width,height] of [[3840,2160],[2560,1600],[1366,768],[390,844],[1680,1050]]) {
    await page.setViewportSize({width,height});
    await expect.poll(() => boardView.evaluate(select => {
      const parent=select.closest(".meridian-board-controls")!;
      const size=parseFloat(getComputedStyle(select).fontSize);
      const tool=parent.querySelector('[data-board-tool="stack"]')!;
      const target=innerWidth<=600?12:parseFloat(getComputedStyle(tool).fontSize);
      const box=select.getBoundingClientRect(), bounds=parent.getBoundingClientRect();
      return size>=target*.9 && box.width>0 && box.left>=bounds.left-1 && box.right<=bounds.right+1
        && parent.scrollWidth<=parent.clientWidth+1;
    })).toBe(true);
  }
  await boardView.selectOption("C");
  await expect(page.locator("[data-meridian-plinth]")).toHaveCount(1);
  await fixture.publish(null, "paused", [], [], []);
  await expect(page.getByTestId("paused-decision")).toBeVisible();
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T26 Meridian counts turns by active seat and keeps sequence IDs separate", async ({ page }) => {
  await quietTable(page);
  await page.emulateMedia({ reducedMotion: "reduce" });
  const fixture = await table(page, { autoPass: false }, "C", "/tabletop");
  const hud = page.locator("[data-meridian-turn]");
  const turn = hud.getByTestId("active-turn-label");
  const advance = async (seat: "C" | "D", seq: number, count: number) => {
    fixture.showTurn(seat, "precombat_main", "main", seq);
    fixture.setAdditionalBoards({ [seat]: { life: 40, in: 1, turns_begun: count } });
    await fixture.publish(null, "active", [], [], []);
    await expect(turn).toHaveAttribute("data-turn-sequence", String(seq));
    await expect(turn).toHaveText(seq ? `Turn ${count} · ${seat}` : "Opening hands");
    await expect(turn).toHaveAttribute("data-short", seq ? `T${count} · ${seat}` : "Start");
  };
  await advance("C", 0, 0);
  await advance("C", 3, 1);
  await advance("D", 4, 1);
  await advance("D", 5, 2); // Extra turn.
  await advance("C", 8, 2);
  for (const [width, height] of [[1366, 768], [1680, 1050], [1920, 1080], [2560, 1440], [3840, 2160]]) {
    await page.setViewportSize({ width, height });
    await expect.poll(() => hud.evaluate(bar => {
      const rail = bar.querySelector("ol")!;
      const selectors = [".rewind-toggle", "[data-priority-stops]", "[data-testid=hold-priority-toggle]",
        ".game-status-line > details > summary"];
      const controls = [...bar.querySelectorAll(selectors.join(","))];
      const bounds = controls.map(control => control.getBoundingClientRect());
      return { overflow: bar.scrollWidth > bar.clientWidth || rail.scrollWidth > rail.clientWidth,
        aligned: selectors.every(selector => bar.querySelector(selector) !== null) &&
          bounds.every(box => box.height > 0 && Math.abs(box.top - bounds[0].top) < 1 && Math.abs(box.height - bounds[0].height) < 1) };
    }), { message: `Turn bar at ${width}×${height}` }).toEqual({ overflow: false, aligned: true });
  }
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T26 uses Meridian phases and keeps play toggles beside Rewind", async ({ page }) => {
  await quietTable(page);
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  fixture.enableFastEmptyPriority();
  await fixture.publish(null, "active", [], [], []);
  const hud = page.locator("[data-meridian-turn]");
  const controls = hud.getByRole("group", { name: "Play automation" });
  const mana = controls.getByTestId("auto-mana-top-toggle");
  const hold = controls.getByTestId("hold-priority-toggle");
  const rewind = hud.getByRole("button", { name: "Rewind", exact: true });
  await expect(mana).toHaveText("Auto-mana");
  await expect(mana).toHaveAttribute("aria-pressed", "true");
  await expect(hold).toHaveText("Hold priority");
  await expect(hold).toHaveAttribute("aria-pressed", "false");
  await expect(rewind).toBeVisible();
  const [manaBox, passBox, rewindBox] = await Promise.all([mana, hold, rewind].map(item => item.boundingBox()));
  expect(passBox!.x).toBeGreaterThan(manaBox!.x + manaBox!.width - 1);
  expect(rewindBox!.x - passBox!.x - passBox!.width).toBeLessThan(20);
  await mana.click();
  await expect(mana).toHaveText("Manual mana");
  await expect(mana).toHaveAttribute("aria-pressed", "false");
  await mana.click();
  await expect(mana).toHaveText("Auto-mana");
  await expect.poll(() => fixture.priorityHolds.at(-1)).toMatchObject({ preserve_empty: false });
  await hold.click();
  await expect(hold).toHaveText("Pass priority");
  await expect(hold).toHaveAttribute("aria-pressed", "true");
  await expect.poll(() => fixture.priorityHolds.at(-1)).toMatchObject({ preserve_empty: true });
  await hold.click();
  await expect(hold).toHaveText("Hold priority");
  await expect.poll(() => fixture.priorityHolds.at(-1)).toMatchObject({ preserve_empty: false });

  const phases = hud.getByRole("list", { name: "Turn phases" });
  await expect(phases.getByRole("button", { name: "Upkeep", exact: true })).toBeVisible();
  await expect(phases.getByRole("button", { name: "Draw", exact: true })).toBeVisible();
  await expect(phases.getByRole("button", { name: "Untap", exact: true })).toHaveCount(0);
  const combat = phases.getByRole("button", { name: "Combat", exact: true });
  await combat.click();
  const popup = hud.getByTestId("meridian-phase-stops");
  const damage = popup.getByRole("group", { name: "After damage", exact: true });
  await expect(popup.getByRole("group", { name: "After attackers", exact: true })).toBeVisible();
  await expect(popup.getByRole("group", { name: "After blockers", exact: true })).toBeVisible();
  for (const seat of ["A", "B", "C", "D", "Every"]) await expect(damage.getByRole("button", { name: seat, exact: true })).toBeVisible();
  await damage.getByRole("button", { name: "A", exact: true }).click();
  await expect(damage.getByRole("button", { name: "A", exact: true })).toHaveAttribute("aria-pressed", "true");
  await page.keyboard.press("Escape");
  await expect(popup).toHaveCount(0);
  await expect(combat).toBeFocused();
  await captureChoiceDock(page, "meridian-top-bar");
});

test("@browser-lifecycle @T26 keeps turn actions together and advances through the current priority owner", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const priority = (id: string): Decision => ({
    id, actor: "A", kind: "priority", sim: 0, allow: ["pass"], cap: "cap:" + id,
    ctx: {}, legal_actions: [{ id: "pass", action: "pass" }],
  });
  const hand = [{ id: "A80", n: "Ready card", t: "Instant" }];
  await fixture.publish(priority("main-priority"), "active", [], [], undefined, hand);
  const cluster = page.getByRole("group", { name: "Turn actions", exact: true });
  const next = cluster.getByRole("button", { name: "Combat", exact: true });
  const pass = cluster.getByRole("button", { name: "Pass priority", exact: true });
  const end = cluster.getByRole("button", { name: "End turn", exact: true });
  const stops = page.locator(".game-topbar [data-priority-stops]");
  const dock = page.getByRole("complementary", { name: "Card viewer, stack and activity" });
  await expect(next).toBeEnabled();
  await expect(async () => {
    const [left, right, bottom] = await Promise.all([next, end, pass].map(item => item.boundingBox()));
    expect(Math.abs(left!.x + left!.width - right!.x)).toBeLessThanOrEqual(2);
    expect(Math.abs(left!.y + left!.height - bottom!.y)).toBeLessThanOrEqual(2);
    expect(bottom!.y + bottom!.height).toBeGreaterThan(748);
  }).toPass({ timeout: 10_000 });
  await expect(stops).toBeVisible();
  await expect(dock.locator("[data-priority-stops]")).toHaveCount(0);
  await stops.click();
  await expect(page.getByText("No phase stops set.", { exact: true })).toBeVisible();
  await page.locator(".priority-controls-panel").getByText("More stop options", { exact: true }).click();
  await expect(page.getByRole("combobox", { name: "Priority stop turn" })).toBeVisible();
  await stops.click();

  await next.click();
  await expect.poll(() => fixture.commands.length).toBe(1);
  expect(fixture.commands[0].action_id).toBe("pass");
  fixture.showTurn("A", "combat", "beginning_combat");
  await fixture.publish(priority("combat-priority"), "active", [], [], undefined, hand);
  await expect.poll(() => fixture.commands.map(c => c.decision_id)).toEqual(["main-priority", "combat-priority"]);
  fixture.showTurn("A", "combat", "declare_attackers");
  await fixture.publish(priority("after-attackers"), "active", [], [], undefined, hand);
  await expect(cluster.getByRole("button", { name: "Second main" })).toBeEnabled();
  expect(fixture.commands).toHaveLength(2);
  await end.click();
  await expect.poll(() => fixture.commands.length).toBe(3);
  fixture.showTurn("B", "beginning", "upkeep");
  await fixture.publish(priority("opponent-priority"), "active", [], [], undefined, hand);
  await expect(end).toHaveCount(0);
  await expect(cluster.getByRole("button", { name: "Pass until my turn", exact: true })).toBeEnabled();
  await expect(pass).toBeEnabled();
  expect(fixture.commands).toHaveLength(3);
});

function feederPriority(id: string, label = "Sacrifice a creature"): Decision {
  const offer = activityPriority(id);
  offer.allow.push("activate");
  offer.legal_actions.push({ id: "activate:A17", action: "activate", source: "A17", label });
  return offer;
}

test("@browser-rules @T26 explains an available ability by Pass priority and updates the prompt with the current decision", async ({ page }) => {
  await quietTable(page);
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: true, autoMana: true }, "B", "/tabletop");
  const source = { id: "A17", n: "Shadowspear", t: "Legendary Artifact — Equipment" };
  const land = { id: "A18", n: "Plains", t: "Basic Land — Plains" };
  const price = { m: { GENERIC: 1 } };
  const ability = { id: "activate:A17:ab2", action: "activate", source: source.id, cost_summary: price,
    label: "Shadowspear — Permanents your opponents control lose hexproof and indestructible until end of turn." };
  const mana = { id: "activate:A18:ab1", action: "activate", source: land.id, mana_ability: true, cost_summary: { tap: true } };
  const window = (id: string, offers: LegalAction[]): Decision => ({
    ...policyPriority, id, cap: "cap:" + id, allow: ["pass", "cast", "activate", "concede"],
    legal_actions: [...policyPriority.legal_actions, mana, ...offers, { id: "concede", action: "concede" }],
  });
  await fixture.publish(window("one-response", [ability]), "active", [], [source, land]);
  await expect(page.getByTestId("meridian-field")).toBeVisible({ timeout: 30_000 });
  const prompt = page.getByTestId("priority-prompt");
  const pass = page.getByRole("button", { name: "Pass priority", exact: true });
  const summary = prompt.locator("summary");
  await expect(summary).toContainText("Activate Shadowspear");
  await expect(summary.getByRole("img", { name: "1 generic mana" })).toBeVisible();
  await expect(pass).toHaveAccessibleDescription(/Waiting for you.*Activate Shadowspear/i);
  await expect(pass).toBeInViewport({ ratio: .99 });
  await captureChoiceDock(page, "priority-ability-desktop");
  await summary.press("Enter");
  await expect(prompt.getByRole("listitem")).toHaveCount(1);
  await expect(prompt).toContainText("lose hexproof");
  await expect(prompt).not.toContainText(/Plains|concede|activate:A17/i);
  await summary.press("Escape");
  await expect(summary).toBeFocused();
  await expect(prompt).not.toHaveAttribute("open");
  expect(fixture.commands).toEqual([]);
  const instant = { id: "A11", n: "Quick Study", t: "Instant" };
  const cast = { id: "cast:A11", action: "cast", card: instant.id, cost_options: [{ id: "normal", requirements: { GENERIC: 2, U: 1 } }] };
  await fixture.publish(window("two-responses", [ability, cast]), "active", [], [source, land], [], [instant]);
  await expect(summary).toContainText("2 actions · 2 cards");
  await expect(summary).not.toContainText("Shadowspear");
  await summary.click();
  await expect(prompt.getByRole("listitem")).toHaveCount(2);
  await expect(prompt.getByRole("list")).toContainText("Cast Quick Study");
  await expect(prompt.getByRole("img", { name: "blue mana" })).toBeVisible();
  await captureChoiceDock(page, "priority-responses-desktop");
  await fixture.publish(window("spell-only", [cast]), "active",
    [{ id: "S1", kind: "spell", ctl: "B", n: "Opponent's spell" }], [], [], [instant]);
  await expect(summary).toContainText("Cast Quick Study");
  await expect(prompt).not.toHaveAttribute("open");
  await expect(prompt).not.toContainText("Shadowspear");
  expect(fixture.commands).toEqual([]);
  await page.getByRole("button", { name: "Resolve", exact: true }).click();
  await expect.poll(() => fixture.commands.map(c => [c.decision_id, c.action_id])).toEqual([["spell-only", "pass"]]);
  await fixture.publish(null);
  await expect(prompt).toHaveCount(0);
});

test("@browser-rules @T26 keeps the available response and pass control reachable on compact tables", async ({ page }) => {
  await quietTable(page);
  await page.setViewportSize({ width: 390, height: 844 });
  const fixture = await table(page, { autoPass: true }, "B", "/tabletop");
  const source = { id: "A17", n: "Stoneforge Mystic", t: "Creature — Kor Artificer", p: 1, q: 2 };
  const ability = { id: "activate:A17:ab2", action: "activate", source: source.id, cost_summary: { tap: true, m: { GENERIC: 1, W: 1 } },
    label: "Stoneforge Mystic — You may put an Equipment card from your hand onto the battlefield." };
  await fixture.publish({ ...policyPriority, id: "phone-response", allow: ["pass", "activate"],
    legal_actions: [...policyPriority.legal_actions, ability] }, "active", [], [source]);
  await expect(page.getByTestId("meridian-field")).toBeVisible({ timeout: 30_000 });
  const prompt = page.getByTestId("priority-prompt");
  const summary = prompt.locator("summary");
  const pass = page.getByTestId("action-pass");
  for (const [width, height] of [[390, 844], [568, 320], [844, 390]]) {
    await page.setViewportSize({ width, height });
    await expect(summary).toBeInViewport({ ratio: .99 });
    await expect(pass).toBeInViewport({ ratio: .99 });
    await expect(summary.getByRole("img", { name: "tap", exact: true })).toBeVisible();
    await captureChoiceDock(page, "priority-ability-" + width);
    await summary.click();
    await expect(prompt).toContainText("Tap this card");
    await expect(pass).toBeInViewport({ ratio: .99 });
    await expect(summary).toBeInViewport({ ratio: .99 });
    await captureChoiceDock(page, "priority-open-" + width);
    await summary.click();
    expect(fixture.commands).toEqual([]);
  }
  await pass.press("Enter");
  await expect.poll(() => fixture.commands.map(c => c.action_id)).toEqual(["pass"]);
});

test("@browser-rules @T26 groups 24 responses behind the actual priority stop without moving Pass priority", async ({ page }) => {
  await quietTable(page);
  await existingGameStops(page, { seatPriorityStops: { B: ["declare_attackers"] } });
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: true, autoMana: true }, "B", "/tabletop");
  const sources = Array.from({ length: 8 }, (_, index) => ({
    id: "A" + index, n: "Signal Tower " + (index + 1), t: "Artifact",
  }));
  const offers = sources.flatMap(source => [1, 2, 3].map(amount => ({
    id: "activate:" + source.id + ":" + amount, action: "activate", source: source.id,
    label: source.n + " — Scry " + amount, cost_summary: { m: { GENERIC: amount } },
  })));
  const mana = sources.map(source => ({
    id: "activate:" + source.id + ":mana", action: "activate", source: source.id, mana_ability: true,
    cost_summary: { tap: true }, label: "Tap for mana",
  }));
  const offer = (id: string): Decision => ({
    ...activityPriority(id), allow: ["pass", "activate", "concede"],
    legal_actions: [...policyPriority.legal_actions, ...mana, ...offers, { id: "concede", action: "concede" }],
  });
  const attacker = { id: "B1", n: "Opponent attacker", p: 3, q: 2, t: "Creature", atk: "A" };
  fixture.showTurn("B", "combat", "declare_attackers");
  fixture.showCombat({ atk: { B1: "A" } });
  await fixture.publish(offer("attack-stop"), "active", [], sources, [attacker]);
  await expect(page.getByTestId("meridian-field")).toBeVisible({ timeout: 30_000 });
  const prompt = page.getByTestId("priority-prompt");
  const summary = prompt.locator(":scope > summary");
  const pass = page.getByRole("button", { name: "Pass priority", exact: true });
  for (const [width, height] of [[1366, 768], [390, 844], [568, 320]]) {
    await page.setViewportSize({ width, height });
    await expect(summary).toContainText("After attackers are declared");
    await expect(summary).toContainText("24 actions · 8 cards");
    await expect(prompt).not.toContainText(/Signal Tower|Tap for mana|concede/i);
    await expect(pass).toHaveCount(1);
    await expect(pass).toBeInViewport({ ratio: .99 });
    await captureChoiceDock(page, "priority-24-" + width);
    await summary.press("Enter");
    const region = prompt.getByRole("region", { name: "Priority details" });
    await expect(region.getByRole("listitem")).toHaveCount(8);
    const first = region.getByRole("listitem").first();
    await expect(first.locator("summary")).toContainText("3 actions");
    await expect(first.getByText("Scry 2")).toBeHidden();
    await first.locator("summary").press("Enter");
    await expect(first.getByText("Scry 2")).toBeVisible();
    await expect(region).not.toContainText(/Tap for mana|concede/i);
    await expect.poll(() => region.evaluate(node => node.scrollHeight > node.clientHeight)).toBe(true);
    await expect(prompt.getByText("↓ Scroll for more", { exact: true })).toBeVisible();
    await expect(pass).toBeInViewport({ ratio: .99 });
    await captureChoiceDock(page, "priority-24-open-" + width);
    await region.focus();
    await region.press("End");
    await expect(region.getByText("Priority stops", { exact: true })).toBeInViewport();
    await expect(prompt.getByText("↑ More above", { exact: true })).toBeVisible();
    await expect(pass).toBeInViewport({ ratio: .99 });
    await region.press("Escape");
    await expect(summary).toBeFocused();
    await expect(region).toHaveCount(0);
    expect(fixture.commands).toHaveLength(0);
  }
  await pass.click();
  await expect.poll(() => fixture.commands.map(c => [c.decision_id, c.action_id])).toEqual([["attack-stop", "pass"]]);
  await fixture.publish(offer("same-step-new-priority"), "active", [], sources, [attacker]);
  await expect(summary).not.toContainText("After attackers");
  await expect(summary).toContainText("24 actions · 8 cards");
  expect(fixture.commands).toHaveLength(1);
});

test("@browser-rules @T26 shows the selected stop without counting skipped abilities as responses", async ({ page }) => {
  await quietTable(page);
  await existingGameStops(page, { priorityStops: ["upkeep"] });
  const fixture = await table(page, { autoPass: true, passWithOptionalActivations: true }, "B", "/tabletop");
  fixture.showTurn("B", "beginning", "upkeep");
  const feeder = [{ id: "A17", n: "Carrion Feeder", t: "Creature" }];
  await fixture.publish(feederPriority("stopped-upkeep"), "active", [], feeder);
  const prompt = page.getByTestId("priority-prompt");
  await expect(prompt.locator("summary")).toContainText("Upkeep");
  await prompt.locator("summary").press("Enter");
  await expect(prompt.getByRole("region")).toBeVisible();
  await expect(prompt.getByRole("list")).toHaveCount(0);
  await expect(prompt).not.toContainText("Carrion Feeder");
  expect(fixture.commands).toHaveLength(0);
  await page.getByTestId("action-pass").click();
  await expect.poll(() => fixture.commands.map(c => c.decision_id)).toEqual(["stopped-upkeep"]);
  await fixture.publish(feederPriority("resumed-upkeep"), "active", [], feeder);
  await expect.poll(() => fixture.commands.map(c => c.decision_id)).toEqual(["stopped-upkeep", "resumed-upkeep"]);
  await expect(prompt).toHaveCount(0);
});

test("@browser-rules @T26 passes unchanged activations until my turn and respects seat stops", async ({ page }) => {
  await existingGameStops(page, {seatPriorityStops:{C:["upkeep"]}});
  const fixture = await table(page, {}, "B", "/tabletop");
  fixture.enableFastEmptyPriority();
  const feeder = [{ id: "A17", n: "Carrion Feeder", t: "Creature" }];
  const publish = (id: string) => fixture.publish(feederPriority(id), "active", [], feeder, []);
  const arm = page.getByRole("button", { name: "Pass until my turn", exact: true });
  const cancel = page.getByRole("button", { name: "Passing until my turn · Cancel", exact: true });
  await publish("first-offer");
  await expect(arm).toBeEnabled();
  expect(fixture.commands).toEqual([]);
  await captureChoiceDock(page, "priority-ready");
  const stops = page.getByTestId("turn-action-stops");
  await expect(stops).toHaveText("Stops 1");
  await stops.press("Enter");
  const menu = page.locator("[data-priority-stops]");
  await expect(menu).toBeFocused();
  await expect(page.getByRole("list", { name: "Configured phase stops" })).toContainText("Seat C");
  await captureChoiceDock(page, "priority-menu");
  await menu.press("Enter");
  expect(fixture.commands).toHaveLength(0);
  await arm.press("Enter");
  await expect.poll(() => fixture.commands.length).toBe(1);
  expect(fixture.priorityHolds.at(-1)).toMatchObject({ seat_steps: { C: ["upkeep"] }, resume_turn_after: 1 });
  fixture.showPriority("B");
  await fixture.publish(null, "active", [], feeder, []);
  await expect(cancel).toBeInViewport({ ratio: 1 });
  await captureChoiceDock(page, "priority-passing");
  fixture.showPriority("A");
  fixture.showTurn("C", "beginning", "upkeep", 2);
  await publish("seat-stop");
  await expect(page.getByTestId("priority-label")).toHaveText("Upkeep");
  await expect(page.getByRole("button", { name: "Pass paused · Cancel" })).toBeEnabled();
  expect(fixture.commands).toHaveLength(1);
  await page.getByTestId("action-pass").click();
  await expect.poll(() => fixture.commands.length).toBe(2);
  fixture.showTurn("D", "beginning", "upkeep", 3);
  await publish("other-seat");
  await expect.poll(() => fixture.commands.map(({ decision_id, action_id, choices }) => [decision_id, action_id, choices]))
    .toEqual([
      ["first-offer", "pass", { pass_turn_sequence: 1, ignored_activation_ids: ["activate:A17"] }],
      ["seat-stop", "pass", {}],
      ["other-seat", "pass", { pass_turn_sequence: 3, ignored_activation_ids: ["activate:A17"] }],
    ]);
  fixture.showTurn("A", "beginning", "upkeep", 4);
  await fixture.publish(activityPriority("return"));
  await expect(page.getByTestId("priority-label")).toHaveText("Your turn");
  await expect(cancel).toHaveCount(0);
  await expect(arm).toHaveCount(0);
  expect(fixture.commands).toHaveLength(3);
});

test("@browser-rules @T26 pauses for selected attacks and targets, ignores changed offers and cancels without passing", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await existingGameStops(page, { holdTargetedCreatures: true, holdOpponentAttacks: true });
  const fixture = await table(page, { autoPass: false, holdTargetedCreatures: true, holdOpponentAttacks: true }, "B", "/tabletop");
  const feeder = [{ id: "A17", n: "Carrion Feeder", t: "Creature" }];
  const arm = page.getByRole("button", { name: "Pass until my turn", exact: true });
  const paused = page.getByRole("button", { name: "Pass paused · Cancel" });
  await fixture.publish(feederPriority("arm"), "active", [], feeder);
  await expect(arm).toBeInViewport({ ratio: 1 });
  await expect(page.getByTestId("turn-action-stops")).toHaveText("Stops");
  await captureChoiceDock(page, "priority-ready-desktop");
  await arm.click();
  await expect.poll(() => fixture.commands.length).toBe(1);
  await fixture.publish(feederPriority("target"), "active",
    [{ id: "S1", kind: "spell", ctl: "B", targets: ["A17"] }], feeder);
  await expect(page.getByTestId("priority-label")).toHaveText("Your creature was targeted");
  await expect(paused).toContainText("Your creature was targeted");
  await captureChoiceDock(page, "priority-paused-desktop");
  expect(fixture.commands).toHaveLength(1);
  await page.getByTestId("action-pass").click();
  await expect.poll(() => fixture.commands.length).toBe(2);
  fixture.showTurn("B", "combat", "declare_attackers");
  fixture.showCombat({ atk: { B17: "A" } });
  await fixture.publish(feederPriority("attack"), "active", [], feeder);
  await expect(page.getByTestId("priority-label")).toHaveText("You are being attacked");
  expect(fixture.commands).toHaveLength(2);
  await page.getByTestId("action-pass").click();
  await expect.poll(() => fixture.commands.length).toBe(3);
  await fixture.publish(feederPriority("changed", "Another cost"), "active", [], feeder);
  await expect.poll(() => fixture.commands.length).toBe(4);
  const cancel = page.getByRole("button", { name: "Passing until my turn · Cancel" });
  await expect(cancel).toBeInViewport({ratio: 1});
  await cancel.click();
  await expect(page.getByTestId("priority-label")).toHaveText("Pass turn canceled");
  await fixture.publish(feederPriority("after-cancel"), "active", [], feeder);
  await expect(page.getByTestId("action-pass")).toBeEnabled();
  expect(fixture.commands.map(command => command.decision_id)).toEqual(["arm", "target", "attack", "changed"]);
});

for (const mode of ["pass until my turn", "auto-pass with optional activations"]) {
  test("@browser-rules @T26 protects a targeted artifact creature with an offered library move during " + mode, async ({ page }) => {
    const autoPass = mode !== "pass until my turn";
    const fixture = await table(page, { autoPass, passWithOptionalActivations: autoPass }, "B", "/tabletop");
    fixture.enableFastEmptyPriority();
    const golem = { id: "A1", n: "Epitaph Golem", t: "Artifact Creature — Golem", p: 3, q: 5 };
    const stylus = { id: "A2", n: "Tel-Jilad Stylus", t: "Artifact" };
    const threat = { id: "S1", kind: "activated_ability", ctl: "B", label: "Seal of Cleansing — Destroy target artifact or enchantment.",
      targets: [golem.id] };
    const priority = (id: string, refs: string[]): Decision => ({
      id, kind: "priority", actor: "A", sim: 0, allow: ["pass", "activate"], cap: "cap:" + id, ctx: {},
      legal_actions: [{ id: "pass", action: "pass" }, {
        id: "activate:A2:ab1", action: "activate", source: stylus.id, cost_summary: { tap: 1 },
        label: "Tel-Jilad Stylus — Put target permanent you own on the bottom of your library.",
        form: { v: 1, fields: [{ name: "targets", control: "targets", required: true,
          schema: { groups: [{ id: "target_0", min: 1, max: 1, legal_refs: refs }] } }], submit_label: "Activate" },
      }],
    });
    const refs = [golem.id, stylus.id];
    await fixture.publish(priority("arm", refs), "active", [], [golem, stylus]);
    if (!autoPass) await page.getByRole("button", { name: "Pass until my turn", exact: true }).click();
    await expect.poll(() => fixture.commands.length).toBe(1);
    await fixture.publish(priority("save", refs), "active", [threat], [golem, stylus]);
    await expect(page.getByTestId("priority-label")).toHaveText("Possible response to protect Epitaph Golem");
    expect(fixture.commands).toHaveLength(1);
    await page.getByTestId("action-pass").click();
    await expect.poll(() => fixture.commands.length).toBe(2);
    await fixture.publish(priority("wrong-target", [stylus.id]), "active", [{ ...threat, id: "S2" }], [golem, stylus]);
    await expect.poll(() => fixture.commands.map(c => c.decision_id)).toEqual(["arm", "save", "wrong-target"]);
    const alternate = priority("intersect", refs);
    alternate.legal_actions[1].label = "Exile target creature you control, then return it to the battlefield.";
    await fixture.publish(alternate, "active", [{ ...threat, id: "S3", kind: "triggered_ability",
      label: "Exile target creature." }], [golem, stylus]);
    await expect(page.getByTestId("priority-label")).toHaveText("Can respond for Epitaph Golem");
    expect(fixture.commands).toHaveLength(3);
    await page.getByTestId("action-pass").click();
    await expect.poll(() => fixture.commands.length).toBe(4);
    const buff = priority("buff", refs);
    buff.legal_actions[1].label = "Target creature gets +2/+2 until end of turn.";
    await fixture.publish(buff, "active", [{ ...threat, id: "S4", label: "Exile target creature." }], [golem, stylus]);
    await expect.poll(() => fixture.commands.length).toBe(5);
  });
}

test("@browser-rules @T26 pass until my turn pauses for legal saves and resumes over routine offers without configured stops", async ({page}) => {
  const fixture = await table(page, { autoPass:false }, "B", "/tabletop");
  fixture.enableFastEmptyPriority();
  const creature = {id:"A17",n:"Ally",t:"Creature",p:2,q:2};
  const spell = {id:"A24",n:"Shelter",t:"Instant",o:"Target creature gains indestructible until end of turn."};
  const removal = {id:"S19",kind:"spell",ctl:"B",n:"Destroy",o:"Destroy target creature.",targets:["A17"]};
  const cast = {action:"cast",id:"cast:A24",card:"A24",label:"Cast Shelter",form:{v:1,fields:[
    {name:"targets",control:"targets",required:true,schema:{groups:[{id:"target",min:1,max:1,legal_refs:["A17"]}]}},
  ],submit_label:"Cast"}};
  const starting = feederPriority("off-turn");
  await fixture.publish(starting,"active",[],[creature]);
  await page.getByRole("button",{name:"Pass until my turn",exact:true}).click();
  await expect.poll(()=>fixture.commands.length).toBe(1);
  const reply = (id:string):Decision => ({...starting,id,ctx:{counterable_spells:["S19"]},
    allow:["pass","activate","cast"],legal_actions:[...starting.legal_actions,cast]});
  await fixture.publish(reply("protection"),"active",[removal],[creature],[],[spell]);
  await expect(page.getByTestId("priority-label")).toHaveText("Possible response to protect Ally");
  expect(fixture.commands).toHaveLength(1);
  await page.getByTestId("action-pass").click();
  await expect.poll(()=>fixture.commands.length).toBe(2);
  fixture.showTurn("C","combat","declare_attackers",2);
  fixture.showCombat({atk:{C6:"A"}});
  await fixture.publish(reply("attack"),"active",[{...removal,kind:"triggered_ability",id:"S20",targets:["B9"]}],[creature],[],[spell]);
  await expect.poll(()=>fixture.commands.length).toBe(3);
  const decision = modal("required",[{name:"objects",control:"refs",label:"Choose",minimum:1,maximum:1,
    required:true,options:[{value:"first",label:"First"},{value:"second",label:"Second"}]}],"choose_cards");
  await fixture.publish(decision,"active",[],[creature]);
  await expect(page.getByTestId("decision-panel")).toBeVisible();
  expect(fixture.commands.map(c=>c.action_id)).toEqual(["pass","pass","pass"]);
  fixture.showTurn("D","postcombat_main","main",3);
  await fixture.publish(feederPriority("back","Changed activation"),"active",[],[creature]);
  await expect.poll(()=>fixture.commands.map(c=>c.decision_id)).toEqual(["off-turn","protection","attack","back"]);
  fixture.showTurn("A","beginning","upkeep",4);
  await fixture.publish(reply("return"),"active",[],[creature],[],[spell]);
  await expect(page.getByTestId("priority-label")).toHaveText("Your turn");
  expect(fixture.commands.length).toBe(4);
});

for (const kind of ["spell","activated_ability","creature","counterable"] as const) {
  test("@browser-rules @T26 pass until my turn obeys configured "+kind+" stop", async ({page}) => {
    const selected = kind === "spell" ? {holdNewSpells:true} : kind === "activated_ability"
      ? {holdNewAbilities:true} : kind === "creature" ? {holdCreatureCast:true} : {holdCounterableSpells:true};
    await existingGameStops(page,selected);
    const fixture = await table(page,{autoPass:false,...selected},"B","/tabletop");
    await fixture.publish(feederPriority("first"));
    await page.getByRole("button",{name:"Pass until my turn",exact:true}).click();
    await expect.poll(()=>fixture.commands.length).toBe(1);
    const offer=feederPriority("new");
    const item={id:"S1",kind:kind==="activated_ability"?kind:"spell",n:"Test",ctl:"B",t:kind==="creature"?"Creature":"Instant"};
    if(kind==="counterable") offer.ctx.counterable_spells=["S1"];
    await fixture.publish(offer,"active",[item]);
    await expect(page.getByRole("button",{name:/Pass paused/})).toBeEnabled();
    expect(fixture.commands.length).toBe(1);
    await page.getByTestId("action-pass").click();
    await expect.poll(()=>fixture.commands.length).toBe(2);
    await fixture.publish(feederPriority("resume"),"active",[item]);
    await expect.poll(()=>fixture.commands.length).toBe(3);
    expect(fixture.commands.map(c=>c.action_id)).toEqual(["pass","pass","pass"]);
  });
}

test("@browser-rules @T26 cancel while syncing holds the next priority and never passes a response", async ({ page }) => {
  const fixture = await table(page, {}, "B", "/tabletop");
  fixture.enableFastEmptyPriority();
  const arm = page.getByRole("button", { name: "Pass until my turn", exact: true });
  const response = feederPriority("response");
  response.allow.push("cast");
  response.legal_actions.push({ id: "cast:A18", action: "cast", card: "A18" });
  await fixture.publish(response, "active", [], [], [], [{ id: "A18", n: "Response", t: "Instant" }]);
  // A deliberate pass may include the currently offered instant. It never arms itself.
  await expect(arm).toBeEnabled();
  expect(fixture.commands).toHaveLength(0);
  await fixture.publish(feederPriority("first"));
  await expect(arm).toBeEnabled();
  let release!: () => void;
  const delayed = new Promise<void>(resolve => { release = resolve; });
  let waiting = false;
  await page.route("**/api/v1/games/*/priority-holds", async route => {
    if (route.request().postDataJSON()?.resume_turn_after) {
      waiting = true;
      await delayed;
    }
    return route.fallback();
  });
  try {
    await arm.click();
    await expect.poll(() => waiting).toBe(true);
    await page.getByRole("button", { name: /Pass paused · Cancel.*Waiting for priority stops/ }).click();
  } finally {
    release();
  }
  await expect.poll(() => fixture.priorityHolds.at(-1)).toMatchObject({ preserve_empty: true });
  expect(fixture.priorityHolds.at(-1)).not.toHaveProperty("resume_turn_after");
  await fixture.publish(activityPriority("after-cancel"));
  await expect(page.getByTestId("priority-label")).toHaveText("Pass turn canceled");
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T26 leaves three turn controls and marks authorized offers on cards and wells", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false, autoMana: false }, "A", "/tabletop");
  const instant = (id: string, n: string) => ({ id, n, t: "Instant" });
  const fromHand = instant("A10", "Ready spell");
  const covered = instant("A20", "Graveyard offer");
  const exile = instant("A30", "Exile offer");
  const commander = { id: "A40", n: "Commander offer", t: "Legendary Creature" };
  const commands = [fromHand, covered, exile, commander].map(card =>
    ({ id: `cast:${card.id}`, action: "cast", label: `Cast ${card.n}`, card: card.id }));
  fixture.setLocalZones({
    cmd: [commander], ex: [exile], gy: [covered, instant("A21", "Unplayable top card")],
  });
  const priority: Decision = {
    id: "busy-meridian-priority", kind: "priority", actor: "A", sim: 0, allow: ["pass", "cast", "activate"],
    cap: "cap:busy-meridian-priority", ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }, ...commands,
      { id: "activate:mana", action: "activate", mana_ability: true, label: "Tap for mana" }],
  };
  const hand = [fromHand, instant("A11", "Unavailable spell")];
  await fixture.publish(priority, "active", [], [], undefined, hand);
  const menu = page.getByTestId("decision-panel");
  await expect(menu.getByRole("button")).toHaveCount(3);
  await expect(menu.getByTestId("action-pass")).toBeInViewport({ ratio: 1 });
  const rail = page.getByRole("complementary", { name: "Card viewer, stack and activity" });
  const [fieldBox, railBox, activityBox, viewerBox] = await Promise.all([
    page.getByTestId("meridian-field").boundingBox(), rail.boundingBox(), rail.getByTestId("activity-panel").boundingBox(),
    rail.getByRole("region", { name: "Card viewer", exact: true }).boundingBox(),
  ]);
  expect(railBox!.x).toBe(fieldBox!.x + fieldBox!.width);
  expect(Math.round(railBox!.x + railBox!.width)).toBe(1366);
  expect(activityBox!.width).toBeGreaterThanOrEqual(railBox!.width - 1);
  expect(viewerBox!.width).toBeGreaterThanOrEqual(railBox!.width - 1);
  const cluster = menu.locator("[data-meridian-action-cluster]");
  await expect(cluster).toHaveCSS("border-top-left-radius", "11px");
  await expect(cluster).toHaveCSS("border-bottom-right-radius", "11px");
  for (const side of ["top", "right", "bottom", "left"]) await expect(cluster).toHaveCSS(`border-${side}-width`, "1px");
  await captureChoiceDock(page, "meridian-flush-rail-and-outlined-priority");
  await expect(menu).not.toContainText(/Your priority|Cast spells|Manual mana/);
  const fan = page.getByTestId("tabletop-hand");
  await expect(fan.locator('[data-fan-entry="A10"]')).toHaveAttribute("data-playable", "true");
  await expect(fan.locator('[data-fan-entry="A11"]')).not.toHaveAttribute("data-playable", "true");
  for (const zone of ["command", "exile", "graveyard"]) {
    await expect(page.getByTestId(`zone-A-${zone}`)).toHaveAttribute("data-playable", "true");
  }
  await page.getByTestId("zone-A-command").press("Enter");
  const gallery = page.getByRole("dialog", { name: "Command zone" });
  await expect(gallery.getByRole("button", { name: "Commander offer" })).toHaveAttribute("data-playable", "true");
  await gallery.getByRole("button", { name: "Close", exact: true }).click();
  await page.getByTestId("zone-A-graveyard").press("Enter");
  const browser = page.getByTestId("zone-browser");
  const offer = browser.getByRole("button", { name: "Cast Graveyard offer", exact: true });
  await expect(offer).toBeVisible();
  await offer.click();
  await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["cast:A20"]);
  await fixture.publish({ ...priority, id: "stack-only", legal_actions: [{ id: "pass", action: "pass" }] }, "active",
    [{ id: "stack-B1", n: "Opponent spell", kind: "spell", ctl: "B" }], [], undefined, hand);
  await expect(menu.getByTestId("action-pass")).toHaveText("Resolve");
  await expect(page.locator("[data-zone-well][data-playable]")).toHaveCount(0);
  await expect(fan.locator("[data-fan-entry][data-playable]")).toHaveCount(0);
  await fixture.publish(null, "active", [], [], undefined, hand);
  await expect(menu.getByTestId("meridian-waiting-action")).toBeDisabled();
  await expect(menu.getByTestId("meridian-waiting-action")).toHaveText("");
});

async function checkPhoneRoster(studio: Locator, owner: boolean) {
  const bust = (id: string) => studio.locator('[data-figure="' + id + '"]');
  const first = await bust("owl").boundingBox();
  const last = await bust("sprout").boundingBox();
  expect(Math.abs(first!.y - last!.y)).toBeLessThan(1);
  const rows = await studio.locator(".np-shelf").evaluate(shelf => {
    const bounds = shelf.getBoundingClientRect();
    const groups = new Map<number, DOMRect[]>();
    for (const button of shelf.querySelectorAll("button")) {
      const rect = button.getBoundingClientRect();
      groups.set(rect.top, [...(groups.get(rect.top) ?? []), rect]);
    }
    return Array.from(groups.values(), row => ({
      count: row.length,
      offset: Math.abs(row[0].left - bounds.left - (bounds.right - row[row.length - 1].right)),
      minSize: Math.min(...row.map(rect => Math.min(rect.width, rect.height))),
    }));
  });
  expect(rows.map(row => row.count)).toEqual([owner ? 4 : 3, 5, 5]);
  for (const row of rows) {
    expect(row.offset).toBeLessThan(1);
    expect(row.minSize).toBeGreaterThanOrEqual(44);
  }
  const start = owner ? "keeper" : "rook";
  for (const [from, key, to] of [
    ["owl", "ArrowUp", "elf"], ["elf", "ArrowDown", "owl"], ["owl", "ArrowUp", "elf"],
    ["elf", "ArrowUp", start], [start, "ArrowLeft", "orrery"], ["orrery", "ArrowRight", start],
  ]) {
    await bust(from).press(key);
    await expect(bust(to)).toBeFocused();
    await expect(bust(to)).toHaveAttribute("aria-pressed", "true");
  }
}

test("@browser-lifecycle @T14 Null Keeper stays visible on the owner but unavailable to another player", async ({page}) => {
  await page.addInitScript(id => {
    localStorage.setItem("np:meridian:looks:1:" + JSON.stringify([id, "defaults", ""]), JSON.stringify({figure:"keeper"}));
    localStorage.setItem("np:tabletop:v1:" + id, JSON.stringify({scene:false}));
  }, guestId);
  const fixture = await table(page, {autoPass:false}, "A", "/tabletop");
  await page.route("**/api/v1/games/*/emotes", route => route.fulfill({
    json:{available:true, can_send:true, emotes:[], figures:{B:"keeper"}},
  }));
  await fixture.publish(null, "active");
  await expect(page.locator('[data-meridian-avatar="B"]')).toHaveAttribute("data-figure-model", "keeper");
  await expect(page.locator('[data-meridian-avatar="A"]')).toHaveAttribute("data-figure-model", "rook");
  await page.locator("summary").filter({hasText:/^Chat$/}).click();
  const panel = page.getByRole("region", {name:"Table chat"});
  await expect(panel.getByLabel("Your figure")).toHaveValue("rook");
  await expect(panel.locator('option[value="keeper"]')).toHaveCount(0);
  await panel.getByRole("button", {name:"Preview", exact:true}).click();
  const studio = page.getByRole("dialog", {name:"Figure preview"});
  await expect(studio.locator("[data-figure]")).toHaveCount(figures.length - 1);
  await expect(studio.locator('[data-figure="keeper"]')).toHaveCount(0);
  await page.setViewportSize({width:390, height:844});
  await checkPhoneRoster(studio, false);
  await studio.getByRole("button", {name:"All figures"}).click();
  await expect(studio.locator(".np-ensemble button")).toHaveText(figures.filter(id => id !== "keeper").map(id => roster[id].name));
});

test("@T14 Keeper permissions filter saved deck overrides and automatic bot assignments", async ({page}) => {
  await page.goto("/");
  const result = await page.evaluate(async guest => {
    const appearancePath = "/src/tabletop/deckAppearance.ts";
    const cosmeticsPath = "/src/tabletop/codexCosmetics.ts";
    const { readLook, saveLook, resolveLook } = await import(appearancePath);
    const { codexCosmetics } = await import(cosmeticsPath);
    saveLook(guest, undefined, {figure:"elf"});
    saveLook(guest, "deck", {figure:"keeper", sleeve:"Eclipse"}, true);
    const owner = resolveLook(guest, "deck", true);
    const other = resolveLook(guest, "deck");
    saveLook(guest, "deck", {figure:"keeper", sleeve:"Moonwake"});
    const saved = readLook(guest, "deck", true);
    const bots = Array.from({length:100}, (_, i) =>
      Object.values(codexCosmetics(String(i), ["A","B","C","D"], ["B","C","D"], {}).figures));
    return {owner, other, saved, bots: bots.flat()};
  }, guestId);
  expect(result.owner).toEqual({figure:"keeper", sleeve:"Eclipse"});
  expect(result.other).toEqual({figure:"elf", sleeve:"Eclipse"});
  expect(result.saved).toEqual({sleeve:"Moonwake"});
  expect(result.bots).toHaveLength(300);
  expect(result.bots).not.toContain("keeper");
});

test("@T14 Meridian keeps the roster responsive on large and phone views",async ({page})=>{
  // Software WebGL can spend over seven seconds on a single 4K interaction.
  test.setTimeout(180_000);
  await quietTable(page);
  await page.setViewportSize({width:3840,height:2160});
  const fixture=await table(page,{autoPass:false},"A","/tabletop",true);
  let current="keeper";
  const sent:string[]=[];
  await page.route("**/api/v1/games/*/emotes",async route=>{
    if(route.request().method()==="POST"){
      current=route.request().postDataJSON().figure;
      sent.push(current);
      return route.fulfill({status:201,json:{figure:current}});
    }
    return route.fulfill({json:{available:true,can_send:true,emotes:[],figures:{A:current}}});
  });
  const state:Decision={id:"figures",kind:"priority",actor:"A",sim:0,allow:["pass"],cap:"cap:figures",ctx:{},legal_actions:[{id:"pass",action:"pass"}]};
  fixture.setAdditionalBoards({ C:{in:1,life:38,hand_n:7,lib_n:90,bf:[]},D:{in:1,life:33,hand_n:7,lib_n:85,bf:[]} });
  await fixture.publish(state,"active",[],[],[],[],{lib_n:90,hand_n:7});
  const board=page.getByTestId("meridian-field");
  const trigger=page.locator("summary").filter({hasText:/^Chat$/});
  await trigger.click();
  const panel=page.getByRole("region",{name:"Table chat"});
  await panel.getByRole("button",{name:"Preview",exact:true}).click();
  const studio=page.locator("dialog.np-figure-dialog");
  await expect(studio).toBeVisible();
  await expect(studio.locator("[data-figure] img")).toHaveCount(figures.length);
  await expect.poll(()=>studio.locator("[data-figure] img").evaluateAll(images=>images.every(node=>(node as HTMLImageElement).naturalWidth>=200))).toBe(true);
  await expect(studio.locator(".np-gesture")).toHaveCount(10);
  await expect(studio.locator("canvas")).toBeVisible();
  await page.waitForTimeout(490);
  await captureChoiceDock(page,"studio-large");
  for(const size of [{width:3840,height:2160},{width:1366,height:768},{width:390,height:844}]){
    await page.setViewportSize(size);
    await page.waitForTimeout(370);
    expect(await studio.evaluate(dialog=>dialog.scrollWidth-dialog.clientWidth)).toBeLessThanOrEqual(1);
    const apply=studio.getByRole("button",{name:"Use figure",exact:true});
    await expect(apply).toBeInViewport({ratio:.99});
    const area=(await studio.locator("canvas").first().boundingBox())!;
    expect(area.width).toBeGreaterThan(size.width*.23);
    if(size.width === 390) {
      await checkPhoneRoster(studio, true);
      await expect(studio.getByRole("button",{name:"Take a hit"})).toBeInViewport({ratio:.99});
    }
    await captureChoiceDock(page,"studio-width-"+size.width);
    await studio.locator('[data-figure="drake"]').click();
    await studio.locator('[data-figure="keeper"]').click();
    await studio.getByRole("button",{name:"Hello",exact:true}).click();
    await apply.scrollIntoViewIfNeeded();
  }
  await studio.getByRole("button",{name:"Close figure preview"}).click();
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T14 compares the full roster in game without sending an emote",async ({page},info)=>{
  test.setTimeout(90_000);
  await page.addInitScript(id => localStorage.setItem("np:tabletop:v1:" + id, JSON.stringify({ scene: false })), guestId);
  await page.setViewportSize({width:1366,height:768});
  const fixture=await table(page,{autoPass:false},"A","/tabletop",true);
  const posts:unknown[]=[];
  let selected="keeper";
  await page.route("**/api/v1/games/*/emotes",async route=>{
    if(route.request().method()==="POST"){
      const body=route.request().postDataJSON();
      posts.push(body);
      selected=body.figure;
      return route.fulfill({status:201,json:{figure:selected}});
    }
    return route.fulfill({json:{available:true,can_send:true,emotes:[],figures:{A:selected}}});
  });
  fixture.setAdditionalBoards({C:{life:40,in:1},D:{life:40,in:1}});
  await fixture.publish(null,"active");
  const url=page.url();
  await page.locator("summary").filter({hasText:/^Chat$/}).click();
  await page.getByRole("region",{name:"Table chat"}).getByRole("button",{name:"Preview",exact:true}).click();
  const studio=page.getByRole("dialog",{name:"Figure preview"});
  await studio.getByRole("button",{name:"All figures"}).click();
  const cast=studio.locator(".np-ensemble");
  await expect(cast.getByRole("button")).toHaveText(figures.map(id => roster[id].name));
  await expect(cast.locator("canvas")).toHaveCount(1);
  const gesture=studio.getByRole("button",{name:"Challenge",exact:true});
  for(const [width,height] of [[1366,768],[390,844],[360,740],[1920,1080],[3840,2160]]){
    await page.setViewportSize({width,height});
    await page.waitForTimeout(750);
    await gesture.click();
    await page.waitForTimeout(385);
    await captureChoiceDock(page,"cast-"+info.project.name+"-"+width);
    const misses=await studio.evaluate(root=>[...root.querySelectorAll("button")].filter(button=>{
      const rect=button.getBoundingClientRect();
      const hit=document.elementFromPoint(rect.left+rect.width/2,rect.top+rect.height/2);
      return !button.contains(hit)||rect.left<0||rect.right>innerWidth||rect.bottom>innerHeight||button.scrollWidth>button.clientWidth+1;
    }).map(button=>button.innerText));
    expect(misses).toEqual([]);
  }
  await page.emulateMedia({reducedMotion:"reduce"});
  await expect(gesture).toBeDisabled();
  await expect(studio.getByRole("button",{name:"Take a hit"})).toBeDisabled();
  await cast.getByRole("button",{name:"Veilwing"}).press("Enter");
  const apply=studio.getByRole("button",{name:"Use figure"});
  await expect(apply).toBeFocused();
  await expect(studio.locator('[data-figure="moth"]')).toHaveAttribute("aria-pressed","true");
  await expect(page).toHaveURL(url);
  expect(posts).toEqual([]);
  await apply.press("Enter");
  await expect(studio).toBeHidden();
  expect(posts).toEqual([{figure:"moth"}]);
  expect(fixture.commands).toHaveLength(0);
});

test("@T14 Meridian samples three gestures in the live figure picker",async ({page})=>{
  test.setTimeout(90_000);
  await page.setViewportSize({width:1366,height:768});
  const fixture=await table(page,{autoPass:false},"A","/tabletop",true);
  let current="keeper";
  const sent:string[]=[];
  await page.route("**/api/v1/games/*/emotes",async route=>{
    if(route.request().method()==="POST"){
      current=route.request().postDataJSON().figure;
      sent.push(current);
      return route.fulfill({status:201,json:{figure:current}});
    }
    return route.fulfill({json:{available:true,can_send:true,emotes:[],figures:{A:current}}});
  });
  const state:Decision={id:"figures",kind:"priority",actor:"A",sim:0,allow:["pass"],cap:"cap:figures",ctx:{},legal_actions:[{id:"pass",action:"pass"}]};
  fixture.setAdditionalBoards({ C:{in:1,life:38,hand_n:7,lib_n:90,bf:[]},D:{in:1,life:33,hand_n:7,lib_n:85,bf:[]} });
  await fixture.publish(state,"active",[],[],[],[],{lib_n:90,hand_n:7});
  const board=page.getByTestId("meridian-field");
  const trigger=page.locator("summary").filter({hasText:/^Chat$/});
  await trigger.click();
  const panel=page.getByRole("region",{name:"Table chat"});
  await panel.getByRole("button",{name:"Preview",exact:true}).click();
  const studio=page.locator("dialog.np-figure-dialog");
  await expect(studio).toBeVisible();
  await expect(studio.locator("[data-figure] img")).toHaveCount(figures.length);
  await expect.poll(()=>studio.locator("[data-figure] img").evaluateAll(images=>images.every(node=>(node as HTMLImageElement).naturalWidth>=200))).toBe(true);
  await expect(studio.locator(".np-gesture")).toHaveCount(10);
  await expect(studio.locator("canvas")).toBeVisible();
  await page.waitForTimeout(490);
  await captureChoiceDock(page,"roster-table");
  const crops=[[ "elf", "Think", [240,530,875,1220]],["ram","Celebrate",[260,530,820,1090]],["hart","Take a hit",[85,169,271,435]]] as const;
  const out=process.env.MTG_TABLETOP_EVIDENCE_DIR!;
  for (const [name,action,at] of crops){
    await studio.locator('[data-figure="'+name+'"]').click();
    await page.waitForTimeout(270);
    const started=Date.now();
    await studio.getByRole("button",{name:action,exact:true}).click();
    for(const [i,delta] of at.entries()){
      const rest=delta+started-Date.now(); if(rest>0) await page.waitForTimeout(rest);
      await page.screenshot({path:out+"/"+name+"-"+i+".png",clip:{x:455,y:98,width:560,height:424}});
    }
  }
  await studio.getByRole("button",{name:"Close figure preview"}).click();
  expect(fixture.commands).toHaveLength(0);
});

test("@T14 Meridian previews the complete figure roster and preserves the selected portrait on graphics loss",async ({page})=>{
  // Two live WebGL interactions per model can each take 3–4s on software rendering.
  test.setTimeout(180_000);
  await quietTable(page);
  await page.setViewportSize({width:1366,height:768});
  const fixture=await table(page,{autoPass:false},"A","/tabletop",true);
  let current="keeper";
  const sent:string[]=[];
  await page.route("**/api/v1/games/*/emotes",async route=>{
    if(route.request().method()==="POST"){
      current=route.request().postDataJSON().figure;
      sent.push(current);
      return route.fulfill({status:201,json:{figure:current}});
    }
    return route.fulfill({json:{available:true,can_send:true,emotes:[],figures:{A:current}}});
  });
  const state:Decision={id:"figures",kind:"priority",actor:"A",sim:0,allow:["pass"],cap:"cap:figures",ctx:{},legal_actions:[{id:"pass",action:"pass"}]};
  fixture.setAdditionalBoards({ C:{in:1,life:38,hand_n:7,lib_n:90,bf:[]},D:{in:1,life:33,hand_n:7,lib_n:85,bf:[]} });
  await fixture.publish(state,"active",[],[],[],[],{lib_n:90,hand_n:7});
  const board=page.getByTestId("meridian-field");
  const trigger=page.locator("summary").filter({hasText:/^Chat$/});
  await trigger.click();
  const panel=page.getByRole("region",{name:"Table chat"});
  await panel.getByRole("button",{name:"Preview",exact:true}).click();
  const studio=page.locator("dialog.np-figure-dialog");
  await expect(studio).toBeVisible();
  await expect(studio.locator("[data-figure] img")).toHaveCount(figures.length);
  await expect.poll(()=>studio.locator("[data-figure] img").evaluateAll(images=>images.every(node=>(node as HTMLImageElement).naturalWidth>=200))).toBe(true);
  await expect(studio.locator(".np-gesture")).toHaveCount(10);
  await expect(studio.locator("canvas")).toBeVisible();
  await page.waitForTimeout(490);
  await captureChoiceDock(page,"roster-table");
  const models=await studio.locator("[data-figure]").evaluateAll(nodes=>nodes.map(n=>n.getAttribute("data-figure")!));
  expect(new Set(models).size).toBe(figures.length);
  for(const [i,id] of models.entries()){
    const selector=studio.locator('[data-figure="'+id+'"]');
    await selector.click();
    await expect(selector).toHaveAttribute("aria-pressed","true");
    await studio.locator(".np-gesture").nth(i%10).click();
    await page.waitForTimeout(385);
    await captureChoiceDock(page,"emote-"+id);
  }
  await studio.locator('[data-figure="hart"]').click();
  await studio.getByRole("button",{name:"Take a hit"}).click();
  await page.waitForTimeout(126);
  await captureChoiceDock(page,"hart-impact");
  await studio.getByRole("button",{name:"Use figure"}).click();
  await expect(studio).toBeHidden();
  expect(sent).toEqual(["hart"]);
  await trigger.click();
  const avatar=board.locator('[data-meridian-avatar="A"]');
  await expect(avatar).toHaveAttribute("data-figure-model","hart");
  await expect(board.locator("[data-avatar-portrait]")).toHaveCount(0);
  await board.locator("canvas").evaluate(canvas=>canvas.dispatchEvent(new Event("webglcontextlost",{cancelable:true})));
  await expect(board.locator("[data-avatar-portrait]")).toHaveCount(4);
  await expect(avatar.locator('[data-avatar-portrait="A"]')).toHaveCSS("background-image",/hart\.webp/);
  await captureChoiceDock(page,"hart-flat");
  expect(fixture.commands).toHaveLength(0);
});

for(const mode of ["normal","reduced","hidden","gap"] as const){
  test("@T34 Meridian resolves public area hits without replaying or stealing priority · "+mode, async({page})=>{
    await page.setViewportSize({width:1366,height:768});
    await page.emulateMedia({reducedMotion:mode==="reduced"?"reduce":"no-preference"});
    const fixture=await table(page,{autoPass:false},"A","/tabletop");
    const field=page.getByTestId("meridian-field");
    const canvas=field.locator("canvas");
    const spell={id:"S8",n:"Pyroclasm",cid:"e4bcd4ea",kind:"spell",ctl:"A"};
    const victims=[
      {id:"B1",cid:"a1cc5e37",n:"Carrion Feeder",t:"Creature",p:1,q:1},
      {id:"B2",cid:"d3a0b660",n:"Birds of Paradise",t:"Creature",p:0,q:1}
    ];
    const keeper={id:"B3",cid:"374e54d8",n:"Aftermath Analyst",t:"Creature",p:1,q:3};
    const source={v:1,kind:"spell",label:"Pyroclasm"};
    const decision=(id:string):Decision=>({id,actor:"A",kind:"priority",sim:0,cap:"cap:"+id,ctx:{},allow:["pass"],legal_actions:[{id:"pass",action:"pass"}]});
    fixture.setLocalZones({gy:[],ex:[],lib_n:91});
    await fixture.publish(decision("before"),"active",[spell],[],[...victims,keeper]);
    await expect(field).toHaveAttribute("data-field-renderer","webgl");
    await expect(canvas).toHaveAttribute("data-environment",/.+/);
    await expect(page.locator(".table-card-viewer")).toContainText("Pyroclasm");
    await page.evaluate(()=>{
      const received:string[]=[];
      const el=document.querySelector("#meridian-battlefield canvas")!;
      (window as any).playedWaves=received;
      new MutationObserver(()=>{
        const kind=el.getAttribute("data-resolution");
        if(kind)received.push(kind);
      }).observe(el,{attributes:true,attributeFilter:["data-resolution"]});
    });
    const hits=[...victims,keeper].map(card=>({recipient:{kind:"card",ref:card.id},amount:2}));
    const events=[
      {id:18,c:"combat.attack",pub:true,a:"B",s:"B attacked with 0 creature(s)."},
      {id:19,c:"combat.attack",pub:true,a:"B",s:"Birds of Paradise attacked A."},
      {id:20,c:"combat.block",pub:true,a:"A",s:"Declared no blockers."},
      {id:21,c:"effect.damage.fixed_set",pub:true,a:"A",s:"Pyroclasm dealt damage.",source,motion:{v:1,kind:"effect_damage",hits}},
      {id:22,c:"stack.resolve",pub:true,a:"A",s:"Resolved Pyroclasm.",source,motion:{v:1,kind:"stack",ref:"S8",arrival:{ref:"A9",seat:"A",zone:"gy"}}},
      ...victims.map((card,i)=>({id:23+i,c:"permanent.destroyed",pub:true,s:card.n+" was destroyed.",cards:[card],
        motion:{v:1,kind:"depart",ref:card.id,seat:"B",to:"gy"}}))
    ];
    const yard=mode==="hidden"?[]:victims;
    fixture.setLocalZones({gy:mode==="hidden"?[]:[{...spell,id:"A9"}],ex:[],lib_n:91});
    fixture.showMotionEvents(events,mode!=="gap");
    await fixture.publish(decision("after"),"active",[],[],[{...keeper,dmg:2}],[],{gy:yard,lib_n:91});
    if(mode==="normal"){
      await expect(canvas).toHaveAttribute("data-resolution","blast");
      await expect(canvas).toHaveAttribute("data-sweep-size","3");
      const summary=page.locator(".impact-summary");
      const recent=page.getByRole("list",{name:"Recent activity"});
      await expect(recent).toContainText("Birds of Paradise attacked");
      await expect(recent).not.toContainText(/0 creature|no blockers/);
      await expect(summary).toContainText("3 hit · 2 destroyed");
      await summary.locator("summary").click();
      await expect(summary.locator(".activity-description")).toHaveCount(2);
      await expect(field.locator('[data-card-ref="B3"]')).toHaveCount(1);
      const pass=page.getByTestId("action-pass");
      await expect(pass).toBeEnabled();
      await pass.press("Enter");
      await expect.poll(()=>fixture.commands.map(c=>c.action_id)).toEqual(["pass"]);
      await page.emulateMedia({reducedMotion:"reduce"});
      await expect(canvas).not.toHaveAttribute("data-resolution",/.+/);
    }else{
      await page.waitForTimeout(220);
      expect(await page.evaluate(()=>(window as any).playedWaves)).toHaveLength(0);
      if(mode==="reduced"){
        // History is backed by its own public reader, separate from the
        // compact event frames that drive the recent activity rail.
        await page.route("**/api/v1/games/*/events/history?*",route=>route.fulfill({json:{
          has_more:false,next_before:null,
          events:events.slice(0,3).reverse().map(({id,c,s,a})=>({id,code:c,summary:s,actor:a,importance:1}))
        }}));
        await page.getByRole("button",{name:"Full screen",exact:true}).click();
        const all=page.getByRole("list",{name:"Game events"});
        await expect(all).toContainText("0 creature(s)");
        await expect(all).toContainText("no blockers");
      }
      expect(fixture.commands).toHaveLength(0);
    }
  });
}

for (const reduced of [false,true]) {
  test("@T15 Meridian batch exile preserves the survivor and can be read by seat · "+(reduced?"reduced":"animated"),async({page})=>{
    test.setTimeout(60000);
    await page.setViewportSize({width:1366,height:768});
    await page.emulateMedia({reducedMotion:reduced?"reduce":"no-preference"});
    const fixture=await table(page,{autoPass:false},"A","/tabletop");
    const spell={id:"S8",cid:"00002340",n:"Silver Passage",kind:"spell",ctl:"A",t:"Sorcery"};
    const source={v:1,kind:"spell",label:spell.n};
    const cards=Array.from({length:8},(_,i)=>({id:"B"+(10+i),cid:"0000412"+i,n:"Visitor "+(i+1),t:"Creature",p:2,q:2}));
    const survivor={id:"B19",cid:"00000180",n:"Vessel",t:"Artifact"};
    fixture.setDefinitions([spell,survivor,...cards]);
    await page.route("**/api/v1/cards/*/image?**",r=>r.fulfill({contentType:"image/svg+xml",
      body:'<svg xmlns="http://www.w3.org/2000/svg" width="488" height="680"><rect width="488" height="680" fill="#164154"/></svg>'}));
    fixture.setLocalZones({gy:[],ex:[],lib_n:91});
    await fixture.publish(null,"active",[spell],[],[...cards,survivor]);
    const field=page.getByTestId("meridian-field");
    const canvas=field.locator("[data-field-paint] canvas");
    await expect(field).toHaveAttribute("data-field-renderer","webgl");
    fixture.showMotionEvents([
      {id:103,c:"effect.public_zone_move_set",pub:true,a:"A",source,s:"Moved eight cards.",
        departure_cues:{v:1,cards:cards.map(card=>({ref:card.id,seat:"B",to:"ex"}))}},
      {id:104,c:"stack.resolve",pub:true,a:"A",source,s:"Resolved Silver Passage.",
        motion:{v:1,kind:"stack",ref:"S8",arrival:{seat:"A",zone:"gy",ref:"A07"}}}
    ]);
    fixture.setLocalZones({gy:[{...spell,id:"A07"}],ex:[],lib_n:91});
    await fixture.publish(null,"active",[],[],[survivor],[],{gy:[],ex:cards,lib_n:91});
    if(reduced)await expect(canvas).not.toHaveAttribute("data-resolution",/.+/);
    else {
      await expect(canvas).toHaveAttribute("data-resolution","banish");
      await expect(canvas).toHaveAttribute("data-sweep-size","8");
    }
    await expect(field.locator("[data-scene-key=B19]")).toBeVisible();
    await expect(field.getByRole("status").filter({hasText:"8 permanents exiled."})).toHaveCount(1);
    const result=page.locator(".impact-summary[data-mass-move=ex]");
    await expect(result.locator("summary")).toContainText("8 exiled");
    await expect(result.locator(".impact-tally")).toContainText("B 8");
    await result.locator("summary").press("Enter");
    await expect(result.locator(".activity-card-link")).toHaveCount(8);
    await expect(result).not.toContainText("Vessel");
    await expect(canvas).not.toHaveAttribute("data-resolution",/.+/);
    expect(fixture.commands).toHaveLength(0);
  });
}

test("@T03 @T05 Meridian compares two authorized cast faces in the action rail",async({page},info)=>{
  await page.setViewportSize({width:1366,height:768});
  const fixture=await table(page,{autoPass:false},"A","/tabletop");
  const faces=[
    {n:"Copper Courier",t:"Artifact Creature",m:"{4}{R}",o:"Double strike, haste",p:"3",q:"4"},
    {n:"Copper Cruiser",t:"Artifact — Vehicle",m:"",o:"First strike, haste",p:"3",q:"2"}
  ];
  const commander={...faces[0],cid:"cc00ff00",id:"A40",cmd:1};
  fixture.setDefinitions([{...commander,faces}]);
  fixture.setLocalZones({cmd:[commander],lib_n:91,ex:[],gy:[],mana:{R:5}});
  const options=faces.map((f,i):LegalAction=>({
    action:"cast",id:"cast:"+i,card:commander.id,from:"command",face:f.n,label:"Cast "+f.n,
    cost:f.m,auto_pay:true,cost_options:[{id:"normal",kind:i?"alternate":"mana",requirements:{GENERIC:i?2:4,R:1}}],
    form:{v:1,fields:[],submit_label:"Cast "+f.n}
  }));
  await fixture.publish({id:"faces",actor:"A",kind:"priority",sim:0,allow:["pass","cast"],cap:"cap:faces",ctx:{},
    legal_actions:[{id:"pass",action:"pass"},...options]},"active",[],[],[]);
  const offer=page.locator('[data-zone-offer][data-card-ref="A40"]').first();
  const dock=page.locator("[data-face-casts]");
  const price = offer.getByTestId("card-offer-cost");
  await expect(price).not.toContainText("Choose an action");
  await expect(price).toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
  await offer.hover();
  const raisedPrice = page.locator('[data-offer-lift="raised"] .mana-text');
  await expect(raisedPrice).toBeVisible();
  await expect(raisedPrice.locator("..")).toHaveCSS("background-color", "rgba(0, 0, 0, 0)");
  await offer.press("Enter");
  await expect(dock).toBeVisible();
  await expect(page.getByTestId("adaptive-decision")).toHaveAttribute("data-decision-presentation","inline");
  const first=dock.getByRole("button",{name:/Cast Copper Courier/});
  const second=dock.getByRole("button",{name:/Cast Copper Cruiser/});
  await expect(first).toHaveAccessibleName(/\{4\}\{R\}.*Double strike, haste/);
  await expect(second).toHaveAccessibleName(/\{2\}\{R\}.*First strike, haste/);
  expect(fixture.commands).toHaveLength(0);
  for(const [width,height] of [[1366,768],[1920,1200],[3840,2160],[390,844]]){
    await page.setViewportSize({width,height});
    await page.waitForTimeout(320);
    const box=await dock.boundingBox();
    const field=await page.getByTestId("meridian-field").boundingBox();
    if(width>1199) expect(box!.x).toBeGreaterThanOrEqual(field!.x+field!.width-1);
    await expect(first).toBeInViewport({ratio:.97});
    await expect(second).toBeInViewport({ratio:.97});
    await captureChoiceDock(page,"cast-faces-"+width);
  }
  await dock.getByRole("button",{name:"Cancel"}).press("Enter");
  expect(fixture.commands).toHaveLength(0);
  await page.setViewportSize({width:1366,height:768});
  await offer.press("Enter");
  await second.press("Enter");
  expect(fixture.commands).toHaveLength(0);
  const confirm=page.locator("form[data-face-payment]");
  await expect(confirm).toBeVisible();
  await expect(confirm.locator("#choice-dialog-description")).toBeVisible();
  await confirm.getByTestId("submit-choice").press("Enter");
  await expect.poll(()=>fixture.commands.map(c=>c.action_id)).toEqual(["cast:1"]);
});

test("@T03 Meridian keeps a short hybrid cost in the rail and submits the selected option once", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const action: LegalAction = {
    id: "cast:A2", card: "A2", action: "cast", label: "Cast Deathrite Shaman",
    cost_options: [{ id: "hybrid-1", kind: "hybrid", requirements: { B: 1 } },
      { id: "hybrid-2", kind: "hybrid", requirements: { G: 1 } }],
    form: { v: 1, fields: [], submit_label: "Cast",
      variants: { field: "cost_option", default: "hybrid-1", options: [
        { value: "hybrid-1", fields: [] }, { value: "hybrid-2", fields: [] },
      ] } },
  };
  await fixture.publish({ id: "hybrid", actor: "A", kind: "priority", sim: 0,
    allow: ["pass", "cast"], cap: "cap:hybrid", ctx: {},
    legal_actions: [{id: "pass", action: "pass"}, action] },
  "active", [], [], [], [{ id: "A2", n: "Deathrite Shaman", t: "Creature", m: "{B/G}" }]);
  const offer = page.getByRole("button", {name: /^Deathrite Shaman, A · Hand/});
  await offer.click();
  await expect(offer).toHaveAttribute("data-latched", "true");
  expect(fixture.commands).toHaveLength(0);
  await offer.click();
  const dialog = page.getByTestId("choice-dialog");
  await expect(dialog).toHaveAttribute("data-compact-payment", "true");
  const options = dialog.getByRole("radio");
  await expect(options).toHaveCount(2);
  const confirm = dialog.getByTestId("submit-choice");
  for (const size of [{width:1366,height:768},{width:3840,height:2160},{width:390,height:844}]) {
    await page.setViewportSize(size);
    for (const element of [confirm, options.first(), options.last(), dialog.getByTestId("cancel-choice")])
      await expect(element).toBeInViewport({ ratio: 1 });
    if (size.width > 600) {
      const rail = await page.locator("[data-meridian-rail]").boundingBox();
      expect((await dialog.boundingBox())!.x).toBeGreaterThanOrEqual(rail!.x - 1);
      await expect(page.getByTestId("activity-panel")).toBeVisible();
    }
    await captureChoiceDock(page, "payment-" + size.width);
  }
  await options.last().check();
  expect(fixture.commands).toHaveLength(0);
  await confirm.click();
  await expect.poll(() => fixture.commands.length).toBe(1);
  expect(fixture.commands[0].choices).toMatchObject({cost_option:"hybrid-2"});
});

test("@T18 keeps the phone Game menu above its panel through a settings change",async({browser})=>{
  const context=await browser.newContext({viewport:{width:390,height:844},isMobile:browser.browserType().name()==="chromium",hasTouch:true,reducedMotion:"reduce"});
  try{
    const page=await context.newPage();
    const fixture=await table(page,{autoPass:false},"A","/tabletop");
    fixture.showTurn("B","precombat_main","precombat_main",2);
    await fixture.publish({id:"menu",kind:"priority",actor:"A",sim:0,allow:["pass"],cap:"cap:menu",ctx:{},legal_actions:[{id:"pass",action:"pass"}]},"active",[],[],[],[],{lib_n:80,hand_n:8});
    page.setDefaultTimeout(4000);
    const trigger=page.getByTestId("open-game-menu");
    await trigger.tap();
    const panel=page.locator(".game-menu-panel");
    await expect(panel).toBeVisible();
    const area=(await trigger.boundingBox())!;
    await expect.poll(async()=> (await panel.boundingBox())!.y).toBeGreaterThanOrEqual(area.y+area.height);
    await page.getByRole("button",{name:"Table settings",exact:true}).tap();
    const settings=page.getByTestId("table-settings");
    await settings.locator(":scope > summary").tap();
    await settings.getByLabel("Table environment").selectOption("grove");
    await captureChoiceDock(page,"touch-menu");
    await trigger.tap();
    await expect(panel).toBeHidden();
    const turn=page.getByTestId("player-B").getByText("Active turn",{exact:true});
    await expect(turn).toBeVisible();
    const tools=page.locator(".meridian-board-controls");
    const box=(await turn.boundingBox())!;
    expect(box.x+box.width).toBeLessThan((await tools.boundingBox())!.x);
    await captureChoiceDock(page,"phone-turn-tools");
    await expect(page.getByTestId("action-pass")).toBeVisible();
    expect(fixture.commands).toHaveLength(0);
  }finally{await context.close();}
});

test("@T03 Meridian only lists currently known cards and closes stale hand details", async ({page})=>{
  await page.setViewportSize({width:1366,height:768});
  const fixture=await table(page,{autoPass:false},"A","/tabletop");
  const priority=(id:string):Decision=>({id,kind:"priority",actor:"A",sim:0,allow:["pass"],cap:"cap:"+id,ctx:{},legal_actions:[{id:"pass",action:"pass"}]});
  const shown=Array.from({length:7},(_,i)=>({id:"known-"+i,n:"Known card "+(i+1),t:"Artifact"}));
  const send=(id:string,rows:typeof shown)=>fixture.publish(priority(id),"active",[],[],[],[],{lib_n:84,hand_n:10,known_hand:rows});
  await send("private",[]);
  const see=page.locator('[data-known-hand="B"]');
  await expect(see).toHaveCount(0);
  await send("first-look",shown);
  await expect(see).toHaveAccessibleName(/7 known/);
  await see.press("Enter");
  const dialog=page.getByTestId("zone-browser");
  await expect(dialog).toContainText("Revealed hand · 7");
  await expect(dialog).toBeInViewport({ratio:1});
  const bounds=(await dialog.boundingBox())!;
  expect(bounds.x).toBeGreaterThan(270);
  expect(bounds.x+bounds.width).toBeCloseTo(1366,0);
  const cards=dialog.locator(".zone-card-grid .hand-card");
  await expect(cards).toHaveCount(7);
  for(const card of await cards.all()){
    await expect(card).toBeInViewport({ratio:1});
    expect((await card.boundingBox())!.width).toBeGreaterThanOrEqual(100);
  }
  await captureChoiceDock(page,"known-hand-side");
  await send("forgotten",[]);
  await expect(see).toHaveCount(0);
  await expect(page.getByText("Known card 1",{exact:true})).toHaveCount(0);
  await expect(dialog).toBeHidden();
  expect(fixture.commands).toHaveLength(0);
});

test("@T14 Meridian compact stack locates an unseen seat without losing the hand",async({page},info)=>{
  test.setTimeout(95000);
  const f=await import("node:fs");
  const out=process.env.MTG_TABLETOP_EVIDENCE_DIR;
  if(out)f.mkdirSync(out,{recursive:true});
  const errors:string[]=[];
  page.on("pageerror",e=>errors.push(e.message));
  await page.setViewportSize({width:390,height:844});
  const fixture=await table(page,{autoPass:false},"A","/tabletop");
  const spell={id:"S12",n:"Lightning Bolt",label:"Lightning Bolt",cid:"4457ed35",ctl:"B",kind:"spell",targets:["C42"]};
  const victim={id:"C42",n:"Goblin Welder",cid:"ab17ce44",t:"Creature — Goblin Artificer",p:1,q:1};
  const hand=Array.from({length:7},(_,i)=>({id:"A"+(i+1),n:"Mountain",t:"Basic Land — Mountain",cid:"a6cf5cf2"}));
  fixture.setLocalZones({hand_n:hand.length});
  fixture.setAdditionalBoards({C:{life:39,in:1,hand_n:5,lib_n:77,bf:[victim]},D:{life:36,in:1,hand_n:6,lib_n:86,bf:[]}});
  const send=(stack:Record<string,JsonValue>[])=>fixture.publish(null,"active",stack,[],[],hand,{lib_n:86,gy:[]});
  await send([]);
  const field=page.getByTestId("meridian-field");
  const ribbon=field.locator("[data-compact-stack]");
  await expect(field.locator("canvas")).toHaveAttribute("data-environment",/.+/);
  await expect(ribbon).toHaveCount(0);
  const box=await field.boundingBox();
  await send([spell]);
  await expect(ribbon).toContainText("Goblin Welder");
  await expect(field.locator('[data-seat="A"] [data-meridian-plinth] small')).toHaveText("7 in hand");
  await expect(field.locator("[data-scene-key][data-card-ref=C42]")).toHaveCount(0);
  expect(await field.boundingBox()).toEqual(box);
  await ribbon.getByRole("button",{name:/View target Goblin Welder on Seat C/}).click();
  await expect(field.locator("[data-scene-key][data-card-ref=C42]")).toHaveCount(1);
  const button=ribbon.getByRole("button",{name:/Show stack, 1 pending/});
  const arrows=page.getByTestId("target-arrow-layer");
  await expect(arrows).toHaveAttribute("data-arrow-count","1",{timeout:3500});
  await button.press("Enter");
  await expect(page.getByTestId("stack-panel")).toBeVisible();
  await expect(page.locator("[data-public-stack-detail]")).toBeVisible();
  await expect(page.locator("[data-public-stack-detail]")).toContainText("Goblin Welder");
  await expect(arrows).toHaveAttribute("data-arrow-count","0",{timeout:3500});
  await expect(page.locator("[data-meridian-sheet=activity] .table-card-viewer")).toBeVisible();
  if(out)await page.screenshot({path:out+"/stack-expanded-"+info.project.name+".png"});
  await page.keyboard.press("Escape");
  await expect(button).toBeFocused();
  await expect(arrows).toHaveAttribute("data-arrow-count","1",{timeout:3500});
  for(const width of [320,360,390,430,768]){
    await page.setViewportSize({width,height:width===320?670:844});
    await page.waitForTimeout(300);
    await expect(ribbon).toBeVisible();
    const geometry=await ribbon.evaluate(node=>{
      const bounds=node.getBoundingClientRect();
      const hit=Array.from(node.querySelectorAll("button")).map(el=>{
        const rect=el.getBoundingClientRect();
        return el.contains(document.elementFromPoint(rect.left+rect.width*.5,rect.top+rect.height*.5));
      });
      const hand=Array.from(document.querySelectorAll("[data-fan-face]")).map(n=>n.getBoundingClientRect().top);
      for(const control of document.querySelectorAll('[data-fan-navigation="pages"] button')){
        const r=control.getBoundingClientRect();
        if(r.width && r.left<bounds.right && r.right>bounds.left && r.top<bounds.bottom && r.bottom>bounds.top) throw Error("Stack covers fan paging");
      }
      return {left:bounds.left,right:bounds.right,hit,bottom:bounds.bottom,smallest:Math.min(...hand)};
    });
    console.log("Stack position",width,geometry);
    if(out)await page.screenshot({path:out+"/stack-"+width+"-"+info.project.name+".png"});
    expect(geometry.left).toBeGreaterThanOrEqual(0);
    expect(geometry.right).toBeLessThanOrEqual(width);
    expect(geometry.hit).toEqual([true,true]);
    expect(geometry.bottom).toBeLessThanOrEqual(geometry.smallest);
  }
  await send([{...spell,targets:["C42","D"]}, {...spell,id:"S10",targets:[]}]);
  await expect(ribbon).toHaveAttribute("data-compact-stack","2");
  await expect(ribbon).toContainText("+1");
  fixture.setAdditionalBoards({C:{life:39,in:1,bf:[{...victim,n:"?",fd:true}]}});
  await send([{...spell,fd:true,n:"?",label:"Should stay hidden"}]);
  await expect(ribbon).not.toContainText(/Should stay hidden|Goblin Welder|C42/);
  await send([]);
  await expect(ribbon).toHaveCount(0);
  expect(errors).toEqual([]);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T34 using a map instrument keeps an arrival on the table", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.clock.install();
  await page.addInitScript(id => localStorage.setItem("np:tabletop:v1:" + id, JSON.stringify({environment:"voyage"})), guestId);
  const fixture = await table(page, {autoPass:false}, "A", "/tabletop");
  await fixture.publish(null, "active", [], [], []);
  const field = page.getByTestId("meridian-field");
  const canvas = field.locator("[data-field-paint] canvas").first();
  await expect(canvas).toHaveAttribute("data-relic-box", /.+/);
  await expect(field).toHaveAttribute("data-field-renderer", "webgl");
  // Keep the wall clock fixed until pauseAt stops timers, even across a slow WebGL frame.
  const readyAt = Date.now();
  await page.clock.setFixedTime(readyAt);
  await page.clock.pauseAt(readyAt);
  await page.clock.setSystemTime(readyAt);
  await page.clock.fastForward(1_000);
  const relic = {id:"fresh", n:"Rising star", t:"Artifact"};
  fixture.showMotionEvents([{id:7,c:"token.create",a:"A",pub:true,
    entry_cues:{v:1,cards:[{seat:"A",ref:relic.id}]}}]);
  await fixture.publish(null, "active", [], [relic], []);
  await page.clock.runFor(60);
  const cue = field.locator('[data-arrival-ref="fresh"]');
  await expect(cue).toHaveCount(1);
  const [x,y]=JSON.parse((await canvas.getAttribute("data-relic-box"))!);
  const rect=(await canvas.boundingBox())!;
  await page.mouse.click(rect.x+x,rect.y+y);
  await page.clock.runFor(48);
  await expect(canvas).toHaveAttribute("data-relic-active", "edge");
  await expect(cue).toHaveCount(1);
  await field.press("Escape");
  await expect(cue).toHaveCount(0);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T14 Harbor answers a signal locally and settles with motion disabled", async ({page}) => {
  await page.clock.install();
  await page.setViewportSize({width:1440,height:900});
  await page.addInitScript(id=>localStorage.setItem("np:tabletop:v1:"+id,JSON.stringify({environment:"voyage"})),guestId);
  const fixture=await table(page,{autoPass:false},"A","/tabletop");
  fixture.setAdditionalBoards({C:{in:1,life:40,bf:[]},D:{in:1,life:40,bf:[]}});
  await fixture.publish(null,"active",[],[],[]);
  const field=page.getByTestId("meridian-field");
  const canvas=field.locator("[data-field-paint] canvas").first();
  await expect(canvas).toHaveAttribute("data-environment","voyage");
  await expect(canvas).toHaveAttribute("data-relic-box",/.+/);
  // Pin the wall clock before pausing, as in T34. A slow render between
  // sampling the page time and pausing must not move the deadline behind us.
  const readyAt = Date.now();
  await page.clock.setFixedTime(readyAt);
  await page.clock.pauseAt(readyAt);
  await page.clock.setSystemTime(readyAt);
  await page.clock.fastForward(3_000);
  const [x,y]=JSON.parse((await canvas.getAttribute("data-relic-box"))!);
  await canvas.click({position:{x,y}});
  await expect(canvas).toHaveAttribute("data-relic-active","edge");
  await canvas.evaluate(n=>n.dispatchEvent(new Event("meridian-card-action")));
  await expect(canvas).toHaveAttribute("data-relic-active","edge");
  // Let the media query stop the edge response, not 3.22 s of wall time.
  await page.emulateMedia({reducedMotion:"reduce"});
  await page.clock.runFor(16);
  await expect(field).toHaveAttribute("data-static-scene","true");
  await expect(canvas).not.toHaveAttribute("data-relic-active",/.+/);
  await expect(canvas).not.toHaveAttribute("data-environment-active",/.+/);
  await expect(canvas).toHaveAttribute("data-surface-model","relief");
  await page.emulateMedia({reducedMotion:"no-preference"});
  await expect(field).not.toHaveAttribute("data-static-scene","true");
  await page.clock.runFor(16);
  const signal=field.getByRole("button",{name:"Cloud Harbor · Signal the harbor"});
  await signal.focus();
  await signal.press("Enter");
  await expect(canvas).toHaveAttribute("data-relic-active","resonance");
  // Switching settings while the old model is moving must not launch a
  // click in the centre of the next board or reallocate the WebGL canvas.
  const first=await canvas.elementHandle();
  const menu=page.getByTestId("open-game-menu");
  await menu.click();
  await page.getByRole("button",{name:"Table settings",exact:true}).click();
  const settings=page.getByTestId("table-settings");
  if(!await settings.evaluate((n:HTMLDetailsElement)=>n.open))await settings.locator(":scope > summary").click();
  const option=settings.getByLabel("Table environment");
  for(const name of ["hive","clock","forge","reef","eclipse"]){
    // Keep the old surface awake through the real settings change. Use
    // the original canvas for input and the live locator for the result.
    await expect.poll(() => first!.evaluate(n => {
      n.dispatchEvent(new Event("meridian-explore"));
      return n.getAttribute("data-environment-active");
    })).toBe("touch");
    await option.selectOption(name);
    // The relic publishes on mount, the surface only after a WebGL draw.
    // Drive one frame per probe. Retry the model pair, never its wake state.
    let snapshot: unknown;
    await expect.poll(async () => {
      await page.clock.runFor(16);
      const { environment, relic, ...state } = await canvas.evaluate((node, original) => ({
        environment: node.getAttribute("data-environment"),
        relic: node.getAttribute("data-relic"),
        sameCanvas: node === original && node.isConnected,
        environmentActive: node.getAttribute("data-environment-active"),
        relicActive: node.getAttribute("data-relic-active"),
      }), first!);
      snapshot = state;
      return [environment, relic];
    }).toEqual([name, name]);
    expect(snapshot).toEqual({ sameCanvas: true, environmentActive: null, relicActive: null });
  }
  await menu.click();
  await page.clock.resume();
  expect(fixture.commands).toHaveLength(0);
});

test("@T14 Meridian scenery yields to play, supports keyboard exploration and idles between turns", async ({page},info)=>{
  test.setTimeout(100_000);
  const fixture=await table(page,{autoPass:false},"A","/tabletop");
  const field=page.getByTestId("meridian-field");
  const canvas=field.locator("canvas").first();
  const errors:string[]=[];
  page.on("pageerror",e=>errors.push(e.message));
  await page.setViewportSize({width:1440,height:900});
  fixture.setAdditionalBoards({C:{in:1,life:40,bf:[]},D:{in:1,life:40,bf:[]}});
  const send=()=>fixture.publish(null,"active",[],[],[],[],{lib_n:91,gy:[]});
  const handoff=async(actor:string,turn:number)=>{
    fixture.showTurn(actor,"beginning","upkeep",turn);
    fixture.showPriority(actor);
    fixture.showMotionEvents([]);
    await send();
  };
  await send();
  await expect(canvas).toHaveAttribute("data-environment",/.+/);
  const menu=page.getByTestId("open-game-menu");
  const settings=page.getByTestId("table-settings");
  const pick=async (name:string)=>{
    await menu.click();
    await page.getByRole("button",{name:"Table settings",exact:true}).click();
    if(!(await settings.evaluate((node:HTMLDetailsElement)=>node.open))) await settings.locator(":scope > summary").click();
    const picker=settings.getByLabel("Table environment");
    expect(await picker.locator("option").count()).toBeGreaterThanOrEqual(22);
    await picker.selectOption(name);
    await menu.click();
    if(name==="quiet") await expect(canvas).not.toHaveAttribute("data-environment",/.+/);
    else await expect(canvas).toHaveAttribute("data-environment",name);
  };
  await pick("reef");
  const explore=field.getByRole("button",{name:"Coral Court · Stir the plankton",exact:true});
  await explore.focus();
  await explore.press("Enter");
  await expect(canvas).toHaveAttribute("data-environment-active","touch");
  await page.emulateMedia({reducedMotion:"reduce"});
  await expect(canvas).not.toHaveAttribute("data-environment-active",/.+/);
  await expect(explore).toHaveCount(0);
  await handoff("B",2);
  await expect(canvas).not.toHaveAttribute("data-edge-life",/.+/);
  await page.emulateMedia({reducedMotion:"no-preference"});
  await page.evaluate(()=>{
    const state=(window as any).edgeFrames={draws:0};
    for(const method of ["drawArrays","drawElements","drawArraysInstanced","drawElementsInstanced"] as const){
      const original=WebGL2RenderingContext.prototype[method];
      Object.defineProperty(WebGL2RenderingContext.prototype,method,{configurable:true,value:function(...args:any[]){
        if (this.canvas.closest?.("#meridian-battlefield")) state.draws++;
        return Reflect.apply(original,this,args);
      }});
    }
  });
  await handoff("D",3);
  await expect(canvas).toHaveAttribute("data-edge-life","reef",{timeout:1800});
  await page.waitForTimeout(915);
  await captureChoiceDock(page,"ambient-shoal");
  await expect(canvas).not.toHaveAttribute("data-environment-active",/.+/);
  await expect(canvas).not.toHaveAttribute("data-edge-life",/.+/);
  await page.waitForTimeout(380);
  const draws=()=>page.evaluate(()=>(window as any).edgeFrames.draws);
  const n=await draws();expect(n).toBeGreaterThan(0);
  await page.emulateMedia({reducedMotion:"reduce"});
  await page.waitForTimeout(500);
  const frozen=await draws();
  await page.waitForTimeout(1550);
  expect(await draws()).toBe(frozen);
  await page.emulateMedia({reducedMotion:"no-preference"});
  await handoff("C",4);
  await expect(canvas).toHaveAttribute("data-edge-life","reef");
  await page.keyboard.press("Escape");
  await field.press("Escape");
  await expect(canvas).not.toHaveAttribute("data-edge-life",/.+/);
  await handoff("A",5);
  await expect(canvas).not.toHaveAttribute("data-edge-life",/.+/);
  await pick("quiet");
  await expect(explore).toHaveCount(0);
  await page.setViewportSize({width:390,height:844});
  await pick("jade");
  await handoff("B",6);
  await expect(canvas).not.toHaveAttribute("data-edge-life",/.+/);
  expect(fixture.commands).toHaveLength(0);
  expect(errors).toEqual([]);
});

test("@T14 reviews the three living tables without issuing moves or drawing at rest", async ({ page },info) => {
  test.setTimeout(95_000);
  const out=process.env.MTG_TABLETOP_EVIDENCE_DIR!;
  const errors:string[]=[];
  page.on("pageerror",error=>errors.push(error.message));
  page.on("console",line=>{if(line.type()==="error" && /shader|webgl/i.test(line.text()))errors.push(line.text().slice(0,200));});
  await page.setViewportSize({width:1366,height:768});
  const fixture=await table(page,{autoPass:false},"A","/tabletop");
  fixture.setLocalZones({lib_n:95,hand_n:0,gy:[],ex:[]});
  fixture.setAdditionalBoards({C:{in:1,life:36,lib_n:79,hand_n:3,bf:[]},D:{in:1,life:22,lib_n:47,hand_n:21,bf:[]}});
  const step:Decision={id:"scenery",kind:"priority",actor:"A",sim:0,allow:["pass"],cap:"cap:scenery",ctx:{},legal_actions:[{id:"pass",action:"pass"}]};
  await fixture.publish(step,"active",[],[],[],[],{hand_n:7,lib_n:91});
  const field=page.getByTestId("meridian-field");
  const canvas=field.locator("canvas").first();
  const panel=page.getByTestId("open-game-menu");
  const pick=async (name:string)=>{
    await panel.click();
    await page.getByRole("button",{name:"Table settings",exact:true}).click();
    const settings=page.getByTestId("table-settings");
    if(!(await settings.evaluate((s:HTMLDetailsElement)=>s.open)))await settings.locator(":scope > summary").click();
    await settings.getByLabel("Table environment").selectOption(name);
    await panel.click();
    await expect(canvas).toHaveAttribute("data-environment",name,{timeout:4500});
    await page.waitForTimeout(200);
  };
  for(const name of ["forge","tide","grove"]){
    await pick(name);
    await captureChoiceDock(page,"world-"+name);
    const box=(await canvas.boundingBox())!;
    await page.mouse.click(box.x+box.width*.59,box.y+box.height*.35);
    await expect(canvas).toHaveAttribute("data-environment-active","touch",{timeout:1200});
    await page.waitForTimeout(610);
    await captureChoiceDock(page,"world-"+name+"-touch");
    await expect(canvas).not.toHaveAttribute("data-environment-active","touch");
    console.log("World",name,"errors",errors);
    expect(fixture.commands).toHaveLength(0);
  }
  await page.emulateMedia({reducedMotion:"reduce"});
  await page.mouse.click(700,330);
  await expect(canvas).not.toHaveAttribute("data-environment-active","touch");
  await page.setViewportSize({width:390,height:844});
  await expect(canvas).toHaveAttribute("data-environment","grove");
  await page.waitForTimeout(800);
  await captureChoiceDock(page,"world-grove-phone");
  await page.setViewportSize({width:3840,height:2160});
  await page.waitForTimeout(1550);
  await captureChoiceDock(page,"world-grove-4k");
  expect(errors).toEqual([]);
});

test("@browser-lifecycle @T18 evolving sleeves lock to the match and award the seated winner once", async ({ page }) => {
  const key = (type: string, id = "") => "np:meridian:looks:1:" + JSON.stringify([guestId, type, id]);
  const deck = "d".repeat(32);
  await page.addInitScript(({ match, look, id, deck, options }) => {
    if (localStorage.getItem(match)) return;
    localStorage.setItem(match, JSON.stringify([[id, deck]]));
    localStorage.setItem(look, JSON.stringify({ sleeve: "Nightbloom", figure: "fox" }));
    localStorage.setItem(options, JSON.stringify({ scene: false }));
  }, { match: key("matches"), look: key("look", deck), id: gameId, deck, options: "np:tabletop:v1:" + guestId });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const stored = (type: string, id = "") => page.evaluate(k => JSON.parse(localStorage.getItem(k) ?? "null"), key(type, id));
  const library = page.getByTestId("player-A").locator('[data-zone-well="lib"]');
  fixture.setLocalZones({ lib_n: 83, turns_begun: 0 });
  await fixture.publish(null);
  await expect(library.locator('[data-sleeve="Nightbloom"]')).toHaveAttribute("data-rank", "0");
  const original = await library.locator("img").first().getAttribute("src");
  expect(await stored("nightbloom")).toBeNull();
  fixture.setLocalZones({ lib_n: 82, turns_begun: 1 });
  await fixture.publish(null);
  await expect.poll(() => stored("nightbloom")).toEqual([gameId]);
  await page.evaluate(k => localStorage.setItem(k, JSON.stringify({ sleeve: "Eclipse" })), key("look", deck));
  await fixture.reloadAndWaitForStream();
  await fixture.publish(null);
  await expect(library.locator('[data-sleeve="Nightbloom"]')).toHaveAttribute("data-rank", "0");
  await expect(library.locator("img").first()).toHaveAttribute("src", original!);
  fixture.setWinner("A");
  await fixture.publish(null, "complete");
  await expect.poll(() => stored("nightbloom", "wins")).toEqual([gameId]);
  await expect(page.getByTestId("game-over-banner")).toContainText("Nightbloom · First turn +1 · Win bonus +1 · 2/10 · Unfurling unlocked");
  await fixture.publish(null, "complete");
  expect(await stored("nightbloom", "wins")).toEqual([gameId]);
  expect(await stored("nightbloom")).toEqual([gameId]);
  expect(await stored("eclipse")).toBeNull();
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T18 Codex seats take distinct unused cosmetics and restore them after reload", async ({ page }) => {
  await page.addInitScript(guestId => {
    localStorage.setItem("np:meridian:sleeve:1:" + guestId, JSON.stringify({ style: "Sunbird" }));
    localStorage.setItem("np:tabletop:v1:" + guestId, JSON.stringify({ motion: false, scene: false }));
  }, guestId);
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  await page.route("**/api/v1/rooms/" + roomId, route => route.fulfill({ json: { room: {
    room_id: roomId, owner_guest_id: guestId, game_id: gameId, status: "active", spectator: false, seat_count: 4,
    seats: ["D", "A", "C", "B"].map(seat => ({ seat, mine: seat === "A", codex: seat !== "A" })),
  } } }));
  await page.route("**/emotes", route => route.fulfill({ json: { available: true, can_send: true, figures: { A: "fox" }, emotes: [] } }));
  await fixture.reloadAndWaitForStream();
  fixture.setLocalZones({ lib_n: 89 });
  fixture.setAdditionalBoards({ C: { life: 40, in: 1, lib_n: 81, bf: [] }, D: { life: 40, in: 1, lib_n: 76, bf: [] } });
  const collect = async () => {
    await fixture.publish(null, "active", [], [], undefined, [], { lib_n: 94, gy: [] });
    const field = page.getByTestId("meridian-field");
    await expect(field.locator('[data-meridian-avatar="A"]')).toHaveAttribute("data-figure-model", "fox");
    await expect(field.locator("[data-sleeve]")).toHaveCount(0);
    const figures = await field.locator("[data-figure-model]").evaluateAll(nodes => nodes.map(node => node.getAttribute("data-figure-model")));
    const backs = await field.locator('[data-zone-well="lib"] img').evaluateAll(nodes => nodes.map(node => node.getAttribute("src")));
    expect(new Set(figures).size).toBe(4);
    expect(new Set(backs).size).toBe(4);
    return { figures, backs: backs.map(src => createHash("sha256").update(src!).digest("hex")) };
  };
  const first = await collect();
  await fixture.reloadAndWaitForStream();
  expect(await collect()).toEqual(first);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T18 custom sleeve survives a default change and releases its local copy at game end", async ({ page }) => {
  await page.addInitScript(guest => {
    const key = "np:meridian:sleeve:1:" + guest;
    if (localStorage.getItem(key)) return;
    const canvas = document.createElement("canvas");
    canvas.width = 384;
    canvas.height = 536;
    localStorage.setItem(key, JSON.stringify({ style: "Custom", print: canvas.toDataURL() }));
    localStorage.setItem("np:tabletop:v1:" + guest, JSON.stringify({ scene: false }));
  }, guestId);
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const original = await page.evaluate(guest => {
    const key = "np:meridian:sleeve:1:" + guest;
    return JSON.parse(localStorage.getItem(key)!).print as string;
  }, guestId);
  fixture.setLocalZones({ lib_n: 83, turns_begun: 1 });
  const image = page.getByTestId("player-A").locator('[data-zone-well="lib"] img');
  await fixture.publish(null);
  await expect(image).toHaveAttribute("src", original);
  await page.evaluate(guest => localStorage.setItem("np:meridian:sleeve:1:" + guest, JSON.stringify({ style: "Eclipse" })), guestId);
  await fixture.reloadAndWaitForStream();
  await fixture.publish(null);
  await expect(image).toHaveAttribute("src", original);
  await fixture.publish(null, "aborted");
  await expect.poll(() => page.evaluate(original => Object.values(localStorage).some(value => value.includes(original)), original)).toBe(false);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T18 spectator and completed snapshots cannot earn sleeve points", async ({ page }) => {
  await page.addInitScript(guest => {
    localStorage.setItem("np:meridian:sleeve:1:" + guest, JSON.stringify({ style: "Eclipse" }));
    localStorage.setItem("np:tabletop:v1:" + guest, JSON.stringify({ scene: false }));
  }, guestId);
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  fixture.setLocalZones({ lib_n: 83, turns_begun: 4 });
  fixture.watchAsConceded(true);
  await fixture.publish(null);
  await expect(page.getByTestId("watch-mode")).toBeVisible();
  fixture.watchAsConceded(false);
  await fixture.reloadAndWaitForStream();
  fixture.setWinner("A");
  await fixture.publish(null, "complete");
  await expect(page.getByTestId("game-over-banner")).toBeVisible();
  expect(await page.evaluate(() => Object.keys(localStorage).filter(k => k.includes('"eclipse"')))).toEqual([]);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T18 @T03 personal sleeves stay on this device and opponent hands carry only counts", async ({ page }) => {
  await quietTable(page);
  await page.setViewportSize({width:1366,height:768});
  const fixture=await table(page,{autoPass:false},"A","/tabletop");
  const commands:string[]=[];
  // Background presence and metrics can run during an upload on a slow
  // renderer. Track mutations together with their actual outbound bodies.
  page.on("request",req => {
    if (req.method() !== "GET") commands.push(req.url() + " " + (req.postData() ?? ""));
  });
  fixture.setLocalZones({lib_n:92,hand_n:0,ex:[],gy:[]});
  fixture.setAdditionalBoards({ C:{life:40,in:1,lib_n:4,hand_n:100,bf:[]}, D:{life:40,in:1,lib_n:99,hand_n:0,bf:[]} });
  await fixture.publish({id:"backs",kind:"priority",actor:"A",sim:0,allow:["pass"],cap:"cap:backs",ctx:{},legal_actions:[{id:"pass",action:"pass"}]},
    "active",[],[],[],[],{hand_n:3,lib_n:95});
  const field=page.getByTestId("meridian-field");
  const anonymous=field.locator("[data-opponent-hand]");
  await expect(field.getByTestId("player-C").locator("[data-opponent-hand]")).toHaveAttribute("data-opponent-hand","100");
  await expect(field.getByTestId("player-C").locator("[data-opponent-hand] img")).toHaveCount(7);
  await expect(field.getByTestId("player-D").locator("[data-opponent-hand]")).toHaveCount(0);
  await expect(anonymous.locator("[data-card-ref], [data-fan-face], [title], button, [tabindex], img:not([alt=''])")).toHaveCount(0);
  const menu=page.getByTestId("open-game-menu");
  await menu.click();
  await page.getByRole("button",{name:"Table settings",exact:true}).click();
  const settings=page.getByTestId("table-settings");
  await settings.locator(":scope > summary").click();
  const samples=settings.getByRole("group",{name:"Card sleeve"});
  await expect(samples).toBeVisible();
  await samples.getByRole("button",{name:"Nightbloom"}).click();
  await expect(samples.getByRole("button",{name:"Nightbloom"})).toHaveAttribute("aria-pressed","true");
  const input=samples.getByLabel("Use my artwork");
  await input.setInputFiles({name:"not-a-print.png", mimeType:"image/png",buffer:Buffer.from("test")});
  await expect(samples.getByRole("status")).toBeVisible();
  const source=await samples.getByRole("button",{name:"Sunbird"}).locator("img").getAttribute("src");
  const sent=commands.length;
  await input.setInputFiles({name:"my-sleeve.png",mimeType:"image/png",buffer:Buffer.from(source!.split(",")[1],"base64")});
  const custom=samples.getByRole("button",{name:"Custom"});
  await expect(custom).toHaveAttribute("aria-pressed","true");
  const saved=await custom.locator("img").getAttribute("src");
  expect(saved).toMatch(/^data:image\/(webp|png);base64,/);
  for (const message of commands.slice(sent)) {
    expect(message).not.toMatch(/\/commands\b|my-sleeve\.png|data:image|multipart\/form-data/);
    expect(message).not.toContain(saved!.split(",")[1]);
  }
  await captureChoiceDock(page,"sleeve-settings");
  await settings.getByLabel("3D battlefield").uncheck();
  const own=field.getByTestId("player-A").locator('[data-zone-well="lib"] img');
  await expect(samples).toContainText("Locked this game · Null Priority");
  await expect(own).toHaveAttribute("src",(await samples.getByRole("button",{name:"Null Priority"}).locator("img").getAttribute("src"))!);
  await expect(own).not.toHaveAttribute("src",saved!);
  const other=field.getByTestId("player-C").locator('[data-zone-well="lib"] img');
  await expect(other).not.toHaveAttribute("src",saved!);
  await samples.getByRole("button",{name:"Remove artwork"}).click();
  await expect(custom).toHaveCount(0);
  await expect(own).not.toHaveAttribute("src",saved!);
  await menu.click();
  expect(fixture.commands).toHaveLength(0);
});

test("Meridian shows active priority, your turn and your own avatar emotes", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const sent: unknown[] = [];
  await page.route("**/emotes", route => {
    if (route.request().method() === "POST") {
      sent.push(route.request().postDataJSON());
      return route.fulfill({ json: { cooldown_ms: 3000 } });
    }
    return route.fulfill({ json: { available: true, can_send: true, emotes: [] } });
  });
  fixture.showTurn("B", "ending", "end_step", 2);
  fixture.showPriority("B");
  await fixture.publish(null);
  const banner = page.getByTestId("your-turn-banner");
  await expect(page.getByTestId("priority-label")).toBeVisible();
  await expect(page.locator('[data-seat="B"][data-has-priority]')).toBeVisible();
  await expect(banner).toHaveCount(0);
  const menu = page.getByRole("dialog", { name: "Table emotes" });
  await page.locator('[data-meridian-avatar="B"]').click();
  await expect(menu).toBeHidden();
  const avatar = page.locator('[data-meridian-avatar="A"]');
  await expect(page.locator(".avatar-emotes")).toHaveCount(1);
  await avatar.click();
  await expect(menu).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(menu).toBeHidden();
  await avatar.click();
  await menu.getByRole("button", { name: "Nice play" }).click();
  await expect.poll(() => sent).toEqual([{ preset: "nice_play" }]);
  await expect(menu).toBeHidden();
  fixture.showTurn("A", "beginning", "upkeep", 3);
  fixture.showPriority("A");
  await fixture.publish(null);
  await expect(banner).toBeVisible();
  await expect(page.locator('[data-seat="A"][data-has-priority]')).toBeVisible();
  await expect(banner).toHaveCount(0);
  fixture.showPriority("B");
  await fixture.publish(null);
  await expect(page.getByTestId("priority-label")).toHaveAttribute("data-seat", "B");
  await expect(banner).toHaveCount(0);
  expect(fixture.commands).toHaveLength(0);
});

for (const width of [1366, 390]) {
  test("@browser-rules stable hand shortcuts follow current permissions at " + width + "px", async ({ page }) => {
    await page.setViewportSize({width, height:width === 390 ? 844 : 768});
    await page.addInitScript(id => localStorage.setItem("np:tabletop:v1:" + id, JSON.stringify({scene:false})), guestId);
    const fixture = await table(page, {autoPass:false}, "A", "/tabletop");
    const first = {id:"Captain", n:"First commander", cmd:1, t:"Legendary Creature"};
    const partner = {id:"Partner", n:"Second commander", cmd:1, t:"Legendary Creature"};
    const grave = {id:"Return", n:"Graveyard spell"};
    const exile = {id:"Exiled", n:"Exile spell"};
    const zones = {cmd:[first,partner,{id:"Map",n:"Dungeon"}], gy:[grave,{id:"Other",n:"Ordinary spell"}],
      ex:[exile,{id:"Secret",n:"?",fd:1}]};
    const hints = {Return:{hand_area:"graveyard"}, Exiled:{hand_area:"exile"}};
    const physical = [{id:"Hand",n:"Physical card"}];
    function update(decision:Decision|null, visible:Record<string,JsonValue> = hints) {
      return fixture.publish(decision, "active", [], [], [], physical, undefined, true, visible);
    }
    fixture.setLocalZones(zones);
    // Compare phases within the same turn. Turn zero shows the enlarged
    // opening hand and deliberately reflows when normal play starts.
    fixture.showTurn("A","beginning","upkeep",1);
    await update(null);
    const hand = page.getByTestId("tabletop-hand");
    const outside = hand.locator("[data-zone-offer]");
    const commander = hand.locator('[data-card-ref="Captain"][data-zone-offer]');
    await expect(hand).toHaveAttribute("data-hand-count","1");
    await expect(hand.getByText("Commander",{exact:true})).toBeVisible();
    await expect(outside).toHaveCount(4);
    await expect(hand.locator("[data-zone-offer][data-playable]")).toHaveCount(0);
    await commander.focus();
    await expect(commander).toHaveAttribute("data-raised","true");
    await commander.press("Enter");
    expect(fixture.commands).toHaveLength(0);
    await commander.press("Escape");
    await captureChoiceDock(page,"stable-hand-resting-" + width);
    const initial = await commander.elementHandle();
    const handSlot = hand.locator("[data-fan-entry=Hand]");
    const before = await handSlot.boundingBox();
    fixture.showTurn("A","precombat_main","main",1);
    const decision: Decision = { id:"live",kind:"priority",actor:"A",sim:0,allow:["cast","pass"],cap:"live",
      ctx:{},legal_actions:[{id:"pass",action:"pass"},...[first,grave,exile].map(card=>({
        id:"cast:"+card.id,action:"cast",card:card.id,cost_options:[{id:"normal",requirements:{GENERIC:2}}]
      }))]};
    await update(decision);
    await expect(hand.locator("[data-zone-offer][data-playable]")).toHaveCount(3);
    await expect(commander).toHaveAttribute("data-castable","true");
    await expect(commander.getByTestId("card-offer-cost")).toBeAttached();
    expect(await initial!.evaluate(el => el.isConnected)).toBe(true);
    if (before) await expect.poll(async () => Math.abs((await handSlot.boundingBox())!.x - before.x)).toBeLessThan(1);
    await captureChoiceDock(page,"stable-hand-playable-" + width);
    if (width === 390) {
      await hand.getByRole("button", {name:"Expand commander offers"}).click();
      const picker = page.getByRole("dialog", {name:"Playable cards"});
      await expect(picker.getByRole("button", {name:"First commander"})).toHaveAttribute("data-playable","true");
      await expect(picker.getByRole("button", {name:"Second commander"})).not.toHaveAttribute("data-playable","true");
      await picker.getByRole("button", {name:"Close"}).click();
    }
    await update({...decision,id:"no-mana",legal_actions:[{id:"pass",action:"pass"}]});
    await expect(outside).toHaveCount(4);
    await expect(hand.locator("[data-zone-offer][data-playable]")).toHaveCount(0);
    await expect(hand.getByTestId("card-offer-cost")).toHaveCount(0);
    fixture.showPriority("B");
    await update(null);
    await expect(outside).toHaveCount(4);
    await update(null,{});
    await expect(outside).toHaveCount(2);
    fixture.setLocalZones({...zones,cmd:[partner]});
    await update(null,{});
    await expect(commander).toHaveCount(0);
    await expect(outside).toHaveCount(1);
    fixture.watchAsConceded(true);
    await update(null,{});
    await expect(hand).toHaveCount(0);
    expect(fixture.commands).toHaveLength(0);
  });
}

test("Meridian separates the castable offer trays from a 100-card hand and puts emotes inside Chat", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  await page.route("**/emotes", route => route.fulfill({ json: { available: true, can_send: true, emotes: [] } }));
  const hand = Array.from({ length: 100 }, (_, index) => ({ id: "Hand" + index, n: "Hand card " + (index + 1) }));
  fixture.setLocalZones({
    cmd: [{ id: "Commander", n: "Visible commander" }],
    ex: [{ id: "Journey", n: "Journeying hero" }, { id: "Future", n: "Future spell", foretold: true }],
    gy: [{ id: "Grave", n: "Returning spell" }, { id: "Return", n: "Second graveyard spell" }],
  });
  await fixture.publish({
    id: "hand-and-offers", kind: "priority", actor: "A", sim: 0, allow: ["cast", "pass"],
    cap: "example", ctx: {},
    legal_actions: [
      { id: "pass", action: "pass" },
      ...["Hand99", "Commander", "Grave", "Return", "Future"].map(card => ({ id: "cast:" + card, action: "cast", card })),
      { id: "cast:Journey", action: "cast", card: "Journey", offer_area: "adventure" },
    ],
  }, "active", [], [], [], hand);
  const top = page.locator(".game-topbar");
  await expect(top.locator("[data-priority-stops]")).toBeVisible();
  await expect(top.getByText("Table emotes", { exact: true })).toBeHidden();
  await top.getByText("Chat", { exact: true }).click();
  await expect(top.getByRole("region", { name: "Table chat" }).getByText("Table emotes", { exact: true })).toBeVisible();
  await top.getByText("Chat", { exact: true }).click();
  const privateHand = page.getByTestId("tabletop-hand");
  const fan = privateHand.getByRole("group", { name: "Hand cards", exact: true });
  const command = privateHand.getByRole("region", { name: "Commander offers" });
  const outside = privateHand.getByRole("region", { name: "Playable cards outside your hand" });
  await expect(privateHand).toHaveAttribute("data-hand-count", "100");
  await expect(privateHand.getByText(/100 in hand \+/)).toHaveCount(0);
  await expect(command.getByText("Commander", { exact: true })).toBeVisible();
  for (const label of ["Adventure", "Foretell", "Graveyard"]) await expect(outside.getByText(label, { exact: true })).toBeVisible();
  const graveyardCards = outside.getByRole("group", { name: "Graveyard" }).getByRole("button");
  await expect(graveyardCards).toHaveCount(2);
  const [firstGraveyard, secondGraveyard] = await Promise.all([
    graveyardCards.first().boundingBox(), graveyardCards.last().boundingBox(),
  ]);
  expect(firstGraveyard!.y).toBe(secondGraveyard!.y);
  expect((secondGraveyard!.x - firstGraveyard!.x) / firstGraveyard!.width).toBeCloseTo(.5, 2);
  expect((await command.boundingBox())!.x).toBeLessThan((await outside.boundingBox())!.x);
  await expect(fan.getByRole("button", { name: /Visible commander|Journeying hero/ })).toHaveCount(0);
  const first = fan.getByRole("button", { name: /^Hand card 1,/ });
  const second = fan.getByRole("button", { name: /^Hand card 2,/ });
  const from = (await first.boundingBox())!;
  await page.mouse.move(from.x + from.width / 2, from.y + from.height * .8);
  await expect(first).toHaveAttribute("data-raised", "true");
  await expect(page.getByRole("complementary", { name: "Card viewer, stack and activity" })).toContainText("Hand card 1");
  await expect(page.locator(".floating-card-preview")).toHaveCount(0);
  const fullHand = await first.locator("[data-fan-face]").boundingBox();
  expect(fullHand!.height).toBeGreaterThan(from.height * 3);
  await captureChoiceDock(page, "meridian-offer-trays-100");
  const next = (await second.boundingBox())!;
  await page.mouse.move(next.x + next.width / 2, next.y + next.height * .8);
  await expect(first).not.toHaveAttribute("data-raised", "true");
  await expect(second).toHaveAttribute("data-raised", "true");
  await page.mouse.wheel(0, 150);
  await expect(second).not.toHaveAttribute("data-raised","true");
  const sweep = (await privateHand.locator("[data-sweep-track]").boundingBox())!;
  await page.mouse.move(sweep.x+sweep.width-1,sweep.y+sweep.height*.75);
  await expect(fan.locator('[data-fan-entry="Hand99"]')).toHaveAttribute("data-raised","true");
  await page.mouse.move(sweep.x+1,sweep.y+sweep.height*.75);
  await expect(first).toHaveAttribute("data-raised","true");
  await fan.getByRole("button").first().focus();
  await page.keyboard.press("End");
  const last = fan.getByRole("button", { name: /^Hand card 100,/ });
  await expect(last).toBeFocused();
  await expect(last).toHaveAttribute("data-castable", "true");
  await captureChoiceDock(page, "meridian-offer-trays-blue-castable");
  const handBottom = await last.locator("[data-fan-face]").evaluate(el => el.getBoundingClientRect().bottom);
  const lifted = privateHand.locator('[data-offer-lift="raised"]');
  for (const [region, name, id] of [
    [command, /Visible commander/, "Commander"],
    [outside, /Journeying hero/, "Journey"],
  ] as const) {
    await region.getByRole("button", { name }).hover();
    await expect(lifted).toHaveCount(1);
    await expect(lifted).toHaveAttribute("data-fan-face", id);
    await expect.poll(() => lifted.evaluate((el, bottom) =>
      Math.abs(el.getBoundingClientRect().bottom - bottom), handBottom)).toBeLessThan(1);
  }
  const firstOffer = graveyardCards.first();
  const secondOffer = graveyardCards.last();
  const resting = (await firstOffer.locator("[data-offer-face]").boundingBox())!;
  const restButton = (await firstOffer.boundingBox())!;
  expect(resting.width).toBeGreaterThanOrEqual(108);
  expect(resting.height / (resting.width / .715)).toBeGreaterThan(.24);
  expect(resting.height / (resting.width / .715)).toBeLessThan(.34);
  await firstOffer.hover({ position: { x: resting.width / 4, y: resting.y - restButton.y + resting.height / 2 } });
  await expect(lifted).toHaveAttribute("data-fan-face", "Grave");
  // Freeze the lift at its first frame. It must not steal input from either
  // underlying offer or its mana cost while the artwork moves.
  expect(await firstOffer.evaluate(button => {
    const image = document.querySelector('[data-offer-lift="raised"]')!;
    const animations = image.getAnimations({ subtree: true });
    for (const animation of animations) { animation.pause(); animation.currentTime = 0; }
    const box = button.getBoundingClientRect();
    const reachable = [.15, .75].every(fraction =>
      document.elementFromPoint(box.x + box.width / 4, box.y + box.height * fraction)?.closest("button") === button);
    for (const animation of animations) animation.play();
    return reachable;
  })).toBe(true);
  await expect(page.getByRole("complementary", { name: "Card viewer, stack and activity" })).toContainText("Returning spell");
  await expect.poll(async () => {
    const box = await lifted.boundingBox();
    return Boolean(box && box.height > 265 && Math.abs(box.y + box.height - handBottom) < 1);
  }).toBe(true);
  const liftedBox = (await lifted.boundingBox())!;
  await page.mouse.move(liftedBox.x + liftedBox.width / 2, liftedBox.y + liftedBox.height / 2);
  await expect(lifted).toHaveAttribute("data-fan-face", "Grave");
  await captureChoiceDock(page, "meridian-off-zone-card-raised");
  await secondOffer.hover();
  await expect(lifted).toHaveAttribute("data-fan-face", "Return");
  await expect(firstOffer).not.toHaveAttribute("data-raised", "true");
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-rules @T05 carries a dragged land straight from release into its landing", async ({ page }) => {
  await page.addInitScript(id => localStorage.setItem("np:tabletop:v1:" + id, JSON.stringify({ scene: false })), guestId);
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const land = { id: "A13", cid: "f5f5f513", n: "Mountain", t: "Basic Land" };
  await page.route("**/api/v1/cards/*/image?**", route => route.fulfill({ contentType: "image/svg+xml",
    body: '<svg xmlns="http://www.w3.org/2000/svg" width="744" height="1040"><rect width="744" height="1040" fill="red"/></svg>' }));
  await fixture.publish({ id: "land", kind: "priority", actor: "A", sim: 0, allow: ["play_land", "pass"], cap: "land", ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }, { id: "play", action: "play_land", card: land.id, from: "hand" }] },
    "active", [], [], [], [land]);
  const slot = page.locator("[data-fan-entry=A13]");
  await expect(slot).toBeVisible();
  const box = (await slot.boundingBox())!;
  const own = (await page.getByTestId("own-battlefield").boundingBox())!;
  await page.mouse.move(box.x + box.width / 2, box.y + box.height * .8);
  await page.mouse.down();
  await page.mouse.move(own.x + own.width * .55, own.y + own.height * .4, { steps: 10 });
  await expect(slot).toHaveAttribute("data-drop-ready", /.+/);
  const drop = (await slot.locator("[data-fan-face]").boundingBox())!;
  await page.mouse.up();
  const preview = page.locator("[data-hand-departure=A13]");
  await expect(preview).toBeVisible();
  await expect(preview).not.toHaveAttribute("data-flight-ref");
  const held = (await preview.boundingBox())!;
  expect(Math.hypot(held.x - drop.x, held.y - drop.y)).toBeLessThan(2);
  await page.evaluate(() => {
    new MutationObserver(() => {
      const node = document.querySelector<HTMLElement>("[data-zone-cue-ref=A13]");
      if (!node || document.body.dataset.landOrigin) return;
      const r = node.getBoundingClientRect();
      document.body.dataset.landOrigin = JSON.stringify([r.x, r.y]);
    }).observe(document.body, { childList: true, subtree: true });
  });
  fixture.showMotionEvents([{ id: 1, c: "land.play", a: "A", pub: true, motion: { v: 1, kind: "land", ref: land.id } }]);
  await fixture.publish(null, "active", [], [land], [], []);
  await expect(page.locator("body")).toHaveAttribute("data-land-origin", /.+/);
  const [x, y] = JSON.parse((await page.locator("body").getAttribute("data-land-origin"))!);
  expect(Math.hypot(x - drop.x, y - drop.y)).toBeLessThan(2);
  await expect(preview).toHaveCount(0);
  await expect(page.locator("[data-tableau-ref]")).toHaveCount(0);
  expect(fixture.commands).toHaveLength(1);
});

test("@browser-lifecycle @T05 rechecks a stationary hover after a land crosses a battlefield card", async ({ page }) => {
  await page.clock.install();
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.setViewportSize({ width: 1366, height: 768 });
  await quietTable(page);
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const land = { id: "A13", cid: "d0110013", n: "Forest", t: "Basic Land" };
  const leader = { id: "A17", cid: "d0110017", n: "Goreclaw", t: "Legendary Creature", cmd: 1, p: 4, q: 3 };
  const remaining = [{ id: "A18", cid: "d0110018", n: "Bear", t: "Creature" }];
  await page.route("**/api/v1/cards/*/image?**", route => route.fulfill({ contentType: "image/svg+xml",
    body: '<svg xmlns="http://www.w3.org/2000/svg" width="744" height="1040"><rect width="744" height="1040" fill="#197443"/></svg>' }));
  await fixture.publish({ id: "land", kind: "priority", actor: "A", sim: 0, allow: ["play_land", "pass"], cap: "land", ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }, { id: "play", action: "play_land", card: land.id, from: "hand" }] },
    "active", [], [leader], undefined, [land, ...remaining]);
  const field = page.getByTestId("meridian-field");
  const canvas = field.locator("canvas:not([data-terrain-bridge])");
  const viewer = page.locator("[data-meridian-viewer]");
  const slot = page.locator("[data-fan-entry=A13]");
  await expect(canvas).toHaveAttribute("data-painted-prints", /A17/, { timeout: 30_000 });
  const card = field.locator("[data-scene-key][data-card-ref=A17]");
  const target = (await card.boundingBox())!;
  const hand = (await slot.boundingBox())!;
  const x = target.x + target.width / 2, y = target.y + target.height / 2;
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 5000));
  await page.mouse.move(hand.x + hand.width / 2, hand.y + hand.height * .8);
  await page.mouse.down();
  await page.mouse.move(hand.x + hand.width / 2, y - 50, { steps: 5 });
  await page.mouse.move(x, y, { steps: 8 });
  await expect(slot).toHaveAttribute("data-drop-ready", /.+/);
  await page.mouse.up();
  await expect(page.locator("[data-hand-departure=A13]")).toBeVisible();
  await page.mouse.move(600, 260);
  fixture.showMotionEvents([{ id: 1, c: "land.play", a: "A", pub: true, motion: { v: 1, kind: "land", ref: land.id } }]);
  await fixture.publish(null, "active", [], [leader, land], undefined, remaining);
  await expect.poll(async () => {
    await page.clock.runFor(16);
    return canvas.getAttribute("data-physical-drop");
  }).toBe(land.id);
  await page.mouse.move(x, y);
  await expect(viewer.getByText(land.n, { exact: true }).first()).toBeVisible();
  // The pointer stays still while the land falls into its own row.
  await page.clock.runFor(1000);
  await expect(canvas).not.toHaveAttribute("data-physical-drop");
  await expect(viewer.getByText(leader.n, { exact: true }).first()).toBeVisible();
  expect(fixture.commands.map(command => command.action_id)).toEqual(["play"]);
});

test("@browser-rules @T05 rejects a stale hand drag and never falls through controls or the rail", async ({ page }, info) => {
  await page.addInitScript(id => localStorage.setItem("np:tabletop:v1:" + id, JSON.stringify({ scene: false })), guestId);
  await page.setViewportSize({ width: 1920, height: 1080 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const source = { id: "A9", n: "Fixture Island", t: "Basic Land" };
  const offer = (id: string, ready = true): Decision => ({
    id, kind: "priority", actor: "A", sim: 0, allow: ["pass", "play_land"], cap: "cap-" + id, ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }, ...(ready ? [
      { id: "land-" + id, action: "play_land", card: source.id, from: "hand" },
    ] : [])],
  });
  const state = (id: string, ready = true) => fixture.publish(offer(id, ready), "active", [], [], [], [source]);
  await state("one");
  const slot = page.locator('[data-fan-entry="A9"]');
  const hint = page.locator("[data-drop-ready]");
  const start = async () => {
    const box = (await slot.boundingBox())!;
    await page.mouse.move(box.x + box.width / 2, box.y + box.height * .8);
    await page.mouse.down();
    const own = (await page.getByTestId("own-battlefield").boundingBox())!;
    await page.mouse.move(own.x + own.width * .55, own.y + own.height * .4, { steps: 10 });
    await expect(slot).toHaveAttribute("data-dragging", "true");
  };
  await start();
  await expect(hint).toBeVisible();
  await captureChoiceDock(page, info.project.name + "-hand-drop-1920");
  for (const destination of [page.getByTestId("zone-A-library"), page.getByTestId("action-pass")]) {
    const box = (await destination.boundingBox())!;
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
    await expect(hint).toHaveCount(0);
  }
  await page.mouse.up();
  await expect(slot).toBeFocused();
  await start();
  await expect(hint).toBeVisible();
  await state("revoked", false);
  await expect(slot).not.toHaveAttribute("data-dragging", "true");
  await expect(hint).toHaveCount(0);
  await state("replacement");
  await page.mouse.up();
  expect(fixture.commands).toHaveLength(0);
  await start();
  await page.setViewportSize({ width: 1366, height: 768 });
  await expect(hint).toHaveCount(0);
  await page.mouse.up();
  expect(fixture.commands).toHaveLength(0);
  await state("inspect", false);
  await start();
  await expect(hint).toHaveCount(0);
  await page.mouse.up();
  expect(fixture.commands).toHaveLength(0);
});

test("Meridian expands an overflowing zone row and casts the exact dragged card", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const cards = Array.from({ length: 15 }, (_, index) => ({ id: "ex-" + index, n: "Exiled land " + index, t: "Land" }));
  fixture.setLocalZones({ ex: cards, ex_n: cards.length });
  await fixture.publish({
    id: "exile-offers", kind: "priority", actor: "A", sim: 0, allow: ["play_land", "pass"], cap: "example", ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }, ...cards.map(card =>
      ({ id: "land:" + card.id, action: "play_land", card: card.id, from: "exile" }))],
  });
  await page.getByRole("button", { name: "Expand playable cards" }).click();
  const picker = page.getByRole("dialog", { name: "Playable cards", exact: true });
  await expect(picker.getByRole("region", { name: "Exile", exact: true }).getByRole("button")).toHaveCount(cards.length);
  const selected = picker.getByRole("button", { name: "Exiled land 11", exact: true });
  const source = (await selected.boundingBox())!;
  const field = (await page.getByTestId("own-battlefield").boundingBox())!;
  await page.mouse.move(source.x + source.width / 2, source.y + source.height / 2);
  await page.mouse.down();
  await page.mouse.move(field.x + field.width * .63, field.y + field.height * .65, { steps: 10 });
  await expect(picker).toBeHidden();
  await page.mouse.up();
  await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["land:ex-11"]);
});

test("the top printed face wins over an adjacent hand hit strip", async ({page}) => {
  await page.setViewportSize({width:1440,height:900});
  await page.emulateMedia({reducedMotion:"reduce"});
  const fixture = await table(page,{autoPass:false},"A","/tabletop");
  const hand=["Llanowar Elves","Forest","Giant Growth","Forest","Goreclaw","Elvish Mystic","Island"]
    .map((n,i)=>({id:"hand"+i,n,t:n==="Forest"?"Basic Land":"Creature"}));
  await fixture.publish(null,"active",[],[],[],hand);
  const forest=page.locator('[data-fan-entry="hand1"]');
  await expect(forest).toBeVisible();
  const point=await forest.evaluate(el=>{
    const face=el.querySelector("[data-fan-face]")!;
    const r=face.getBoundingClientRect();
    // Locate actual Forest pixels under the left lip of the visible title.
    for(let y=innerHeight-10;y>innerHeight-90;y-=3)for(let x=r.left+4;x<r.left+50;x+=3){
      if(document.elementFromPoint(x,y)?.closest("[data-fan-face]")===face)return {x,y};
    }
  });
  expect(point).toBeDefined();
  await page.mouse.move(point!.x,point!.y);
  await expect(forest).toHaveAttribute("data-raised","true");
  expect(fixture.commands).toHaveLength(0);
});

test("guided attacks aim at a defender and preview only non-vigilant taps", async ({page})=>{
  await page.setViewportSize({width:1440,height:900});
  const fixture=await table(page,{autoPass:false},"A","/tabletop");
  const cards=[{id:"A11",n:"Llanowar Elves",t:"Creature",p:1,q:1},{id:"A12",n:"Serra Angel",t:"Creature",k:["Vigilance"],p:4,q:4}];
  fixture.showTurn("A","combat","declare_attackers");
  await fixture.publish({id:"aim",kind:"combat.attackers",actor:"A",sim:0,allow:["attack"],cap:"cap:aim",
    ctx:{allows_empty_attack:false,lesson_step:"attack"},legal_actions:[{id:"attack",action:"attack",form:{
      v:1,fields:[{name:"attackers",label:"Attackers",control:"assignment_map",required:true,allow_none:true,
        rows:cards.map(card=>({value:card.id,options:[{value:"B",label:"Seat B"}]}))}],submit_label:"Confirm"}}]},
    "active",[],cards,[]);
  const source=page.locator('[data-scene-key="A11"]');
  const angel=page.locator('[data-scene-key="A12"]');
  const target=page.locator('[data-seat-target="B"]');
  const submit=page.locator("[data-meridian-attack-actions]").getByTestId("submit-choice");
  await source.press("Enter");
  await expect(target).toHaveAttribute("data-combat-choice","available");
  await expect(source).toHaveAttribute("data-tapped","true");
  await expect(submit).toBeDisabled();
  await source.press("Enter");
  await expect(source).not.toHaveAttribute("data-tapped","true");
  await angel.press("Enter");
  await expect(target).toHaveAttribute("data-combat-choice","available");
  await expect(angel).not.toHaveAttribute("data-tapped","true");
  await target.press("Enter");
  await expect(submit).toBeDisabled();
  await source.press("Enter");
  await target.press("Enter");
  await expect(submit).toBeEnabled();
  expect(fixture.commands).toHaveLength(0);
});

test("Meridian gives only current cast offers a blue hand aura", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const hand = [
    { id: "A01", n: "Lightning Bolt", t: "Instant", m: "{R}" },
    { id: "A02", n: "Ponder", t: "Sorcery", m: "{U}" },
    { id: "A03", n: "Island", t: "Basic Land" },
    { id: "A04", n: "Street Wraith", t: "Creature" },
  ];
  const priority = (id: string, legal: LegalAction[]): Decision => ({ id, cap: "example", actor: "A",
    kind: "priority", sim: 0, allow: ["pass", "cast", "activate", "play_land"], ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }, ...legal] });
  const bolt = { id: "bolt", action: "cast", card: "A01", from: "hand" };
  const cycle = { id: "cycle", action: "activate", source: "A04", from: "hand", label: "Cycle" };
  const castable = page.locator("[data-fan-entry][data-castable]");
  await fixture.publish(priority("main", [bolt, cycle, { id: "land", action: "play_land", card: "A03" },
    { id: "ponder", action: "cast", card: "A02" }]), "active", [], [], [], hand);
  await expect(castable).toHaveCount(2);
  const face = page.locator('[data-fan-face="A01"]');
  const aura = await face.evaluate(node => getComputedStyle(node).outlineColor);
  await fixture.publish(priority("respond", [bolt, cycle]), "active", [{ id: "S1", kind: "spell", n: "Sol Ring", ctl: "B" }], [], [], hand);
  await expect(castable).toHaveCount(1);
  await expect(castable).toHaveAttribute("data-fan-entry", "A01");
  await expect(page.locator('[data-fan-entry="A04"]')).toHaveAttribute("data-playable", "true");
  await page.locator('[data-fan-entry="A01"]').focus();
  await expect(face).toHaveCSS("outline-color", aura);
  fixture.showPriority("B");
  await fixture.publish(null, "active", [], [], [], hand);
  await expect(castable).toHaveCount(0);
  await expect(face).not.toHaveCSS("outline-color", aura);
  expect(fixture.commands).toHaveLength(0);
});

test("Meridian yields Siege-Gang and allows a sick Skirk Prospector to sacrifice a Goblin", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: true, autoMana: true }, "A", "/tabletop");
  const skirk = { id: "A27", n: "Skirk Prospector", t: "Creature — Goblin", sick: 1,
    o: "Sacrifice a Goblin: Add {R}.", p: 1, q: 1 };
  const goblin = { id: "T3", n: "Goblin Token", t: "Token Creature — Goblin", tok: 1, p: 1, q: 1 };
  const offer: Decision = {
    id: "siege", cap: "example", actor: "A", kind: "priority", sim: 0, allow: ["pass", "activate"], ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }, {
      id: "priest", action: "activate", source: "A84", label: "Priest of Forgotten Gods",
      cost_summary: { tap: 1, choose_cost: [{ k:"sacrifice_one", n:2, z:"battlefield" }] },
    }],
  };
  await fixture.publish(offer, "active", [{ id: "S18", kind: "spell", ctl: "A", n: "Siege-Gang Commander" }]);
  await expect.poll(() => fixture.commands.map(c => c.decision_id)).toEqual(["siege"]);
  await fixture.publish({ ...offer, id: "skirk", legal_actions: [offer.legal_actions[0], {
    id: "skirk-mana", action: "activate", source: skirk.id, mana_ability: true, from: "battlefield",
    label: "Skirk Prospector — Add {R}.", cost_summary: {choose_cost: [
      { k: "sacrifice_one", n: 1, z: "battlefield", q:{subtypes_all:["goblin"]}, legal_refs:[skirk.id,goblin.id] },
    ]},
    form: {v:1, fields:[{name:"cost_cards",control:"refs",minimum:1,maximum:1,required:true,
      label:"Sacrifice",options:[{value:skirk.id,label:skirk.n},{value:goblin.id,label:goblin.n}]}],submit_label:"Activate"},
  }] }, "active", [], [skirk, goblin], []);
  const board = page.getByTestId("own-battlefield");
  await board.locator('[data-card-ref="A27"]').first().press("Enter");
  await expect(page.getByTestId("decision-panel")).toContainText("Sacrifice");
  await board.locator('[data-card-ref="T3"]').first().press("Enter");
  await expect(page.getByTestId("decision-panel")).toContainText("Goblin Token");
  expect(fixture.commands).toHaveLength(1);
});

test("Meridian holds a selected source through priority and separates ability payment from confirmation", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: true, passWithOptionalActivations: true }, "B", "/tabletop");
  const creature = { id: "A07", n: "Vermin Gorger", t: "Creature",
    activation_rows: [{ref:"ab1",cost:"{T}, Sacrifice another creature",effect:"Each opponent loses 2 life and you gain 2 life.",
      text:"{T}, Sacrifice another creature: Each opponent loses 2 life and you gain 2 life."}],
    o: "{T}, Sacrifice another creature: Each opponent loses 2 life and you gain 2 life." };
  const payment = { id: "A08", n: "Elvish Mystic", t: "Creature" };
  const second = { id: "A09", n: "Birds of Paradise", t: "Creature" };
  const stack = ["Counterspell", "Swords to Plowshares", "Sol Ring"].map((n, i) =>
    ({ id: "S" + (i + 1), kind: "spell", ctl: "B", label: n, n }));
  const decision: Decision = {
    id: "gorger", cap: "example", actor: "A", kind: "priority", sim: 0, allow: ["pass", "activate"], ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }, {
      id: "pay", action: "activate", source: creature.id, ability:"ab1", label: "Vermin Gorger — Each opponent loses 2 life and you gain 2 life.",
      cost_summary: { tap: 1, choose_cost: [{ k: "sacrifice_one", n: 1, z: "battlefield", t: "Creature", other: 1 }] },
      form: { v: 1, fields: [{ name: "cost_cards", control: "refs", minimum: 1, maximum: 1, required: true,
        label: "Sacrifice", options: [{ value: payment.id, label: payment.n }, { value: second.id, label: second.n }] }], submit_label: "Activate" },
    }],
  };
  fixture.showPriority("B");
  // Leave the hovered payment to the left of the card-side menu.
  await fixture.publish(null, "active", stack, [payment, second, creature], []);
  const board = page.getByTestId("own-battlefield");
  const source = board.getByRole("button", { name: "Inspect Vermin Gorger", exact: true });
  const inspectField = async (anchor: Locator) => {
    const box = (await anchor.boundingBox())!;
    await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  };
  const popover = page.locator(".floating-card-preview[data-full-print]");
  await inspectField(source);
  await expect(popover).toContainText(creature.n);
  await source.press("Enter");
  const panel = page.getByRole("region", { name: "Card viewer", exact: true });
  const ability = panel.getByRole("button", { name: /Each opponent loses/ });
  await expect(ability).toContainText("Queue");
  await expect(page.getByTestId("pinned-permanent")).toContainText(creature.n);
  const reader = page.getByRole("region", { name: "Card viewer", exact: true });
  await expect(reader).toContainText(creature.n);
  await inspectField(board.getByRole("button", { name: "Inspect Elvish Mystic", exact: true }));
  await expect(popover).toContainText(creature.n);
  await inspectField(source);
  await expect(page.getByTestId("pinned-permanent")).toContainText(creature.n);
  await expect(page.locator("[data-stack-ref]")).toHaveCount(3);
  const top = page.locator('[data-stack-ref="S1"]');
  await expect(top.getByRole("button", { name: /Inspect Counterspell · Stack #1/ })).toBeVisible();
  await expect(top).not.toContainText("Stack #1");
  fixture.showPriority("A");
  await fixture.publish(decision, "active", stack, [payment, second, creature], []);
  await expect(ability).toBeEnabled();
  await expect(ability).toContainText("Activate");
  await ability.click();
  await expect(page.getByTestId("submit-choice")).toHaveText("Choose 1 creature");
  await expect(reader).toContainText(creature.n);
  await captureChoiceDock(page, "sacrifice-selection");
  await expect(page.getByTestId("submit-choice")).toBeDisabled();
  await board.getByRole("button", { name: "Inspect Elvish Mystic", exact: true }).press("Enter");
  const review = page.getByRole("dialog", { name: "Confirm ability" });
  await expect(review).toContainText("Sacrifice Elvish Mystic");
  await expect(reader).toContainText(creature.n);
  expect(fixture.commands).toHaveLength(0);
  await review.getByRole("button", { name: "Back" }).click();
  await expect(review).toHaveCount(0);
  expect(fixture.commands).toHaveLength(0);
  await expect(page.getByTestId("submit-choice")).toBeDisabled();
  await expect(board.locator('[data-payment="eligible"]')).toHaveCount(2);
  await board.getByRole("button", { name: "Inspect Elvish Mystic", exact: true }).press("Enter");
  await review.getByRole("button", { name: "Confirm" }).click();
  await expect(review).toHaveCount(0);
  await expect(page.getByTestId("action-pass")).toBeEnabled();
  await expect(page.getByTestId("pinned-permanent")).toHaveCount(0);
  await expect(reader.getByRole("button", { name: "Unpin card" })).toHaveCount(0);
  expect(fixture.commands.map(command => command.action_id)).toEqual(["pay"]);
  expect(fixture.commands[0].choices).toEqual({ cost_cards: [payment.id] });
  // Only a fresh priority window may resume automatic passes.
  await fixture.publish({ ...decision, id: "after-payment", legal_actions: [decision.legal_actions[0]] },
    "active", stack, [creature, second], []);
  await expect.poll(() => fixture.commands.map(command => command.decision_id)).toEqual(["gorger", "after-payment"]);
  expect(fixture.commands[1].action_id).toBe("pass");
});

function fieldAbility(targetId = "A03", onlyOpponent = false, minimum = 1) {
  const source = { id: "A01", n: "Field Observer", t: "Creature" };
  const payer = { id: "A02", n: "Elvish Mystic", t: "Creature" };
  const target = { id: targetId, n: "Birds of Paradise", t: "Creature" };
  const decision: Decision = {
    id: "field-ability", cap: "example", kind: "priority", actor: "A", sim: 0, allow: ["pass", "activate"], ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }, {
      id: "mark", source: source.id, action: "activate", label: "Field Observer — Put a +1/+1 counter on target creature.",
      cost_summary: { m: { GENERIC: 1 }, tap: 1, choose_cost: [
        { k: "sacrifice_one", n: 1, z: "battlefield", other: 1, q: { types_any: ["creature"] } },
      ] },
      target_costs: { prices: [
        { targets: { creature: [payer.id] }, modes: [], label: "Pay {1}" },
        { targets: { creature: [target.id] }, modes: [], label: "Pay {3}{B}" },
      ] },
      form: { v: 1, submit_label: "Activate", fields: [
        { name: "cost_cards", label: "Sacrifice", required: true, control: "refs", minimum: 1, maximum: 1,
          options: [{ value: payer.id, label: payer.n }] },
        { name: "targets", label: "Targets", control: "targets", required: true,
          schema: { groups: [{ id: "creature", label: "Target creature", min: minimum, max: 1, legal_refs: onlyOpponent ? [target.id] : [payer.id, target.id] }] } },
      ] },
    }],
  };
  return { source, payer, target, decision };
}

test("@T08 @T18 a keyboard target stays identifiable while its page print decodes", async ({page}) => {
  await page.setViewportSize({width:1366,height:768});
  const fixture=await table(page,{autoPass:false},"A","/tabletop");
  const {source,payer,target,decision}=fieldAbility("C93",true);
  const cards=Array.from({length:48},(_,i)=>({id:"C"+(110+i),n:"Sentinel "+i,t:"Creature",p:1,q:1}));
  const gated={...target,cid:"cafebabe",p:0,q:1};
  let release!:()=>void, requested=false;
  const ready=new Promise<void>(resolve=>{release=resolve;});
  await page.route("**/api/v1/cards/*/image?**", async route=>{
    if (route.request().url().includes(gated.cid)) { requested=true; await ready; }
    await route.fulfill({contentType:"image/svg+xml",body:
      '<svg xmlns="http://www.w3.org/2000/svg" width="672" height="936"><rect width="672" height="936" fill="#385544"/></svg>'});
  });
  fixture.setAdditionalBoards({C:{life:40,in:1,bf:[...cards,gated]},D:{life:40,in:1,bf:[]}});
  await fixture.publish(decision,"active",[],[source,payer],[]);
  const field=page.getByTestId("meridian-field");
  const card=(ref:string)=>field.locator('[data-scene-key][data-card-ref="'+ref+'"]');
  try {
    await expect(field).toHaveAttribute("data-field-renderer","webgl");
    await expect(card(target.id)).toHaveCount(0);
    await card(source.id).press("Enter");
    await page.locator(".table-card-viewer .inline-activation").click();
    await expect(card(target.id)).toHaveAttribute("data-eligible-target","true");
    await expect.poll(()=>requested).toBe(true);
    await expect(card(target.id)).toContainText(target.n);
    await expect(card(target.id)).toHaveAttribute("tabindex","0");
    await card(target.id).focus();
    await page.keyboard.press("PageUp");
    await expect(card(target.id)).toHaveCount(0);
    await page.keyboard.press("PageDown");
    await expect(card(target.id)).toBeFocused();
  } finally { release(); }
  await expect(card(target.id)).not.toContainText(target.n);
  await page.keyboard.press("Enter");
  await expect(card(payer.id)).toHaveAttribute("data-payment","eligible");
  await page.setViewportSize({width:1440,height:900});
  await expect.poll(() => field.evaluate(root => {
    const lane = root.querySelector('[data-lane="C:creatures"]');
    const picker = lane?.querySelector("[data-lane-pages]")?.getBoundingClientRect();
    const cards = [...lane?.querySelectorAll("[data-scene-key]") ?? []];
    return picker && cards.length && cards.every(n => n.getBoundingClientRect().top >= picker.bottom-1);
  })).toBe(true);
  await card(payer.id).press("Enter");
  const review=page.getByRole("dialog",{name:"Confirm ability"});
  await expect(review).toContainText(target.n);
  await expect(review).toContainText(payer.n);
  expect(fixture.commands).toHaveLength(0);
  await review.getByRole("button",{name:"Confirm"}).press("Enter");
  await expect.poll(()=>fixture.commands.map(c=>c.action_id)).toEqual(["mark"]);
});

test("Meridian picks a target and sacrifice on the field and edits each before confirming once", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const { source, payer, target, decision } = fieldAbility();
  await fixture.publish(decision, "active", [], [source, payer, target], []);
  const field = page.getByTestId("own-battlefield");
  const card = (name: string) => field.getByRole("button", { name: "Inspect " + name, exact: true });
  const draft = page.getByTestId("public-action-draft");
  const review = page.getByRole("dialog", { name: "Confirm ability" });
  await card(source.n).press("Enter");
  await page.locator(".table-card-viewer .inline-activation").click();
  await expect(field.locator("[data-eligible-target]")).toHaveCount(2);
  await expect(draft.getByRole("button", { name: "Choose from list" })).toHaveCount(0);
  for (let attempt = 0; attempt < 2; attempt++) {
    await card(target.n).press("Enter");
    await expect(page.getByTestId("submit-choice")).toHaveText("Choose 1 creature");
    await expect(card(payer.n)).toHaveAttribute("data-payment", "eligible");
    await expect(card(target.n)).toHaveAttribute("data-targeted", "true");
    await expect(draft).not.toContainText(payer.n);
    await expect(draft).not.toContainText(target.n);
    await card(payer.n).press("Enter");
    await expect(review).toContainText("Target Birds of Paradise");
    await expect(review).toContainText("Sacrifice Elvish Mystic");
    await expect(review.getByRole("img", { name: "3 generic mana" })).toBeVisible();
    await expect(field.locator(`[data-card-ref="${payer.id}"][data-payment="selected"]`)).toHaveCount(1);
    if (!attempt) {
      await review.getByRole("button", { name: "Back" }).click();
      await expect(card(payer.n)).toHaveAttribute("data-payment", "eligible");
      await expect(card(target.n)).toHaveAttribute("data-targeted", "true");
      await draft.getByRole("button", { name: "Back" }).click();
      await expect(field.locator("[data-payment], [data-targeted]")).toHaveCount(0);
    }
  }
  expect(fixture.commands).toHaveLength(0);
  await review.getByRole("button", { name: "Confirm" }).click();
  await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["mark"]);
  expect(fixture.commands[0].choices).toEqual({ cost_cards: [payer.id], targets: { creature: [target.id] } });
});

test("Meridian speaker hover adjusts master volume without a game command", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  await fixture.publish(null);
  await page.getByRole("button", { name: /^Game volume,/ }).hover();
  const volume = page.locator("[data-meridian-volume]").getByRole("slider", { name: "Master volume" });
  await volume.hover();
  await volume.fill("37");
  await expect(volume).toHaveValue("37");
  await volume.press("Escape");
  await expect(volume).toBeHidden();
  expect(fixture.commands).toHaveLength(0);
});

test("Desktop optional payment fits the activity rail and keeps confirmation in place", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  await fixture.publish(modal("rail-payment", [{ name: "pay", control: "boolean", required: true,
    legal_values: [true, false] }], "offer_optional_mana_payment"));
  const choice = page.locator("[data-rail-choice]");
  const submit = choice.getByTestId("submit-choice");
  await expect(submit).toBeVisible();
  const rect = (await choice.boundingBox())!;
  expect(rect.x).toBeGreaterThan(1000);
  expect(rect.y).toBeGreaterThan(350);
  const before = (await submit.boundingBox())!;
  await choice.getByRole("radio", { name: "Decline" }).check();
  expect((await submit.boundingBox())!.y).toBeCloseTo(before.y, 0);
  expect(fixture.commands).toHaveLength(0);
  await submit.click();
  await expect.poll(() => fixture.commands.map(command => command.choices)).toEqual([{ pay: false }]);
});

test("@browser-rules Meridian shows the live equip price without hover and clears a withdrawn reduction", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 800 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const text = "Equip {1} ({1}: Attach to target creature you control. Equip only as a sorcery.)";
  const effect = "Attach this Equipment to target creature you control. Activate only as a sorcery.";
  const source = {
    id: "blade", cid: "cde26d69", n: "Leonin Scimitar", t: "Artifact — Equipment", m: "{1}",
    o: "Equipped creature gets +1/+1.\n" + text,
    activation_rows: [{ ref: "ab2", line: 1, text, cost: "{1}", effect, queueable: true }],
  };
  const smith = { id: "smith", n: "Auriok Steelshaper", t: "Creature — Human Soldier", p: 1, q: 1 };
  const body = { id: "body", n: "Grizzly Bears", t: "Creature — Bear", p: 2, q: 2 };
  const original = {
    id: "activate:blade:ab2", action: "activate", from: "battlefield", source: "blade", ability: "ab2",
    label: source.n + " — " + effect, cost_summary: { m: { GENERIC: 1 } },
    target_schema: { categories: ["permanent"], legal_refs: ["body"], controller: "you", count: 1, creature: true },
  };
  const discounted = { ...original, activation_mana: { kind: "equip", printed: { GENERIC: 1 }, current: { GENERIC: 0 } } };
  const decision: Decision = { id: "discount", cap: "example", kind: "priority", actor: "A", sim: 0,
    allow: ["pass", "activate"], ctx: {}, legal_actions: [{ id: "pass", action: "pass" }, discounted] };
  await fixture.publish(decision, "active", [], [source, smith, body]);
  const card = page.getByRole("button", { name: "Inspect Leonin Scimitar", exact: true });
  await card.focus();
  await page.keyboard.press("Enter");
  await page.mouse.move(1, 1);
  const row = page.locator(".table-card-viewer .inline-activation");
  const price = row.locator(".activation-effective");
  await expect(price).toBeVisible();
  await expect(price).toContainText("Equip {0} · Reduced from {1}");
  await expect(price.getByRole("img", { name: "0 generic mana" })).toBeVisible();
  await expect(price.getByRole("img", { name: "1 generic mana" })).toBeVisible();
  const dir = process.env.MTG_TABLETOP_EVIDENCE_DIR;
  if (dir) await page.screenshot({ path: dir + "/equip-zero.png", animations: "disabled" });

  await fixture.publish({ ...decision, id: "normal", legal_actions: [decision.legal_actions[0], original] },
    "active", [], [source, body]);
  await expect(price).toHaveCount(0);
  await expect(row).toContainText(text);
  await fixture.publish({ ...decision, id: "unavailable", allow: ["pass"], legal_actions: [decision.legal_actions[0]] },
    "active", [], [{ ...source, activation_rows: [{ ...source.activation_rows[0], queueable: false, reason: "Not enough available mana" }] }, body]);
  await expect(row).toHaveAttribute("aria-disabled", "true");
  await expect(price).toHaveCount(0);
  expect(fixture.commands).toHaveLength(0);
});

test("Bloodstained Mire keeps its art and rules through activation and enlarged inspection", async ({page}) => {
  await page.setViewportSize({ width: 1600, height: 900 });
  const fixture = await table(page, {autoPass:false}, "A", "/tabletop");
  const cost = "{T}, Pay 1 life, Sacrifice this land";
  const effect = "Search your library for a Swamp or Mountain card, put it onto the battlefield, then shuffle.";
  const text = cost + ": " + effect;
  const source = { id:"mire", cid:"b100d001", n:"Bloodstained Mire", t:"Land", o:text,
    activation_rows:[{ref:"ab0", line:0, text, cost, effect, queueable:true}] };
  await page.route("**/api/v1/cards/*/image?**", route=>route.fulfill({contentType:"image/svg+xml",body:
    '<svg xmlns="http://www.w3.org/2000/svg" width="672" height="936"><rect width="672" height="936" fill="#385544"/></svg>'}));
  await fixture.publish({id:"mire-test",cap:"example",kind:"priority",actor:"A",sim:0,allow:["pass","activate"],ctx:{},
    legal_actions:[{id:"pass",action:"pass"},{id:"fetch",action:"activate",source:source.id,ability:"ab0",
      label:source.n+" — "+effect,cost_summary:{life:1,tap:1,sac_self:1}}]},"active",[],[source]);
  const mire = page.getByRole("button", {name:"Inspect Bloodstained Mire",exact:true});
  const viewer = page.getByRole("region",{name:"Card viewer",exact:true});
  const row = viewer.locator(".inline-activation");
  await mire.focus();
  await expect(row).toBeVisible();
  await viewer.getByLabel("Card viewer contents").selectOption("both");
  const picture = viewer.locator(".inspector-art img");
  await expect(picture).toBeVisible();
  const image = await picture.elementHandle();
  const paragraph = await row.elementHandle();
  await mire.press("Enter");
  await row.click();
  await expect(row).toHaveAttribute("data-selected","true");
  await expect(row).toBeDisabled();
  await expect(page.getByTestId("choice-dialog")).toContainText("Pay 1 life");
  await expect(picture).toBeInViewport();
  expect(await image!.evaluate(node=>node.isConnected)).toBe(true);
  expect(await paragraph!.evaluate(node=>node.isConnected)).toBe(true);
  await page.getByTestId("cancel-choice").click();
  await expect(row).toBeEnabled();
  await picture.click();
  const enlarged = page.getByRole("dialog",{name:"Card viewer: Bloodstained Mire"});
  await enlarged.locator(".inline-activation").click();
  await expect(enlarged).toHaveCount(0);
  await expect(row).toHaveAttribute("data-selected","true");
  expect(fixture.commands).toHaveLength(0);
  await page.getByTestId("submit-choice").click();
  await expect.poll(()=>fixture.commands.map(command=>command.action_id)).toEqual(["fetch"]);
});

test("Desktop ability stays in the pinned reader and only commits a reviewed target", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const { source, payer, target, decision } = fieldAbility();
  await fixture.publish(decision, "active", [], [source, payer, target], []);
  const field = page.getByTestId("own-battlefield");
  const card = (id: string) => field.locator('[data-scene-key][data-card-ref="' + id + '"]');
  async function clickCard(id: string) {
    const rect = (await card(id).boundingBox())!;
    await page.mouse.click(rect.x + rect.width / 2, rect.y + rect.height / 2);
  }
  const menu = page.getByRole("region", { name: "Card viewer", exact: true });
  const row = menu.locator(".inline-activation");
  await expect(card(source.id)).toBeVisible();
  await clickCard(source.id);
  await expect(row).toBeVisible();
  await page.mouse.move(4, 4);
  await expect(row).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(menu.getByRole("button", {name:"Pin card",exact:true})).toBeVisible();
  await clickCard(source.id);
  await expect(row).toBeVisible();
  await page.mouse.click(4, 4);
  await expect(row).toBeVisible();
  const original = await row.elementHandle();
  await row.click();
  await expect(row).toHaveAttribute("data-selected","true");
  await expect(card(target.id)).toHaveAttribute("data-eligible-target", "true");
  await card(target.id).focus();
  await expect(menu).toContainText(source.n);
  expect(await original!.evaluate(element => element.isConnected)).toBe(true);
  await clickCard(target.id);
  const arrow = page.getByTestId("target-arrow-layer");
  await expect(arrow).toHaveAttribute("data-source-ref", source.id);
  await expect(arrow).toHaveAttribute("data-arrow-count", "1");
  await clickCard(payer.id);
  const review = page.getByRole("dialog", { name: "Confirm ability" });
  await expect(review).toContainText(target.n);
  expect(fixture.commands).toHaveLength(0);
  await review.getByRole("button", { name: "Confirm" }).click();
  await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["mark"]);
  await fixture.publish(null, "active", [{ id: "S1", ctl: "A", kind: "activated_ability", label: source.n,
    targets: [target.id], trace: { source: { ref: source.id } } }], [source, target], []);
  await expect(arrow).toHaveAttribute("data-source-ref", "S1");
  await expect(arrow).toHaveAttribute("data-arrow-count", "1");
  await fixture.publish(null, "active", [{ id: "S2", ctl: "A", kind: "activated_ability", label: source.n,
    targets: [source.id], trace: { source: { ref: source.id } } }], [source, target], []);
  await expect(arrow).toHaveAttribute("data-source-ref", "S2");
  await expect(card(source.id)).toHaveAttribute("data-targeted", "true");
  await expect(arrow).toHaveAttribute("data-arrow-count", "1");
});

test("Meridian binds live paragraphs to exact offers across grants and loss", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const text = "{3}{U}: Target player draws a card.";
  const source = { id: "king", n: "Kenrith, the Returned King", t: "Legendary Creature", o: "Vigilance\n" + text,
    activation_rows: [{ ref: "printed", cost: "{3}{U}", effect: "Target player draws a card.", line: 1, text }] };
  const decision: Decision = { id: "choose", cap: "example", kind: "priority", actor: "A", sim: 0,
    allow: ["pass","activate"], ctx: {}, legal_actions: [{id:"pass",action:"pass"},
      ...["grant","printed"].map(ability => ({ id: "use-" + ability, ability, action:"activate", source: source.id,
        label:"Target player draws a card.", cost_summary:{m:{GENERIC:3,U:1}} }))] };
  const granted = { ...source, display_v1:{text_mode:"override",text:source.o+"\n"+text},
    activation_rows:[...source.activation_rows,{ ...source.activation_rows[0], ref:"grant",line:2 }] };
  await fixture.publish(decision,"active",[],[granted]);
  const king = page.getByRole("button", { name: "Inspect Kenrith, the Returned King", exact: true });
  await expect(king).toBeVisible();
  await king.focus();
  await page.keyboard.press("Enter");
  const rows = page.locator(".table-card-viewer .inline-activation");
  await expect(rows).toHaveCount(2);
  await expect(rows.first()).toHaveAttribute("data-activation", "printed");
  await expect(rows.last()).toHaveAttribute("data-activation", "grant");
  await fixture.publish({ ...decision,id:"lost",legal_actions:[decision.legal_actions[0],decision.legal_actions[2]] },
    "active",[],[source]);
  await expect(rows).toHaveCount(1);
  await expect(rows).toHaveAttribute("data-activation", "printed");
  expect(fixture.commands).toHaveLength(0);
  await rows.click();
  await expect.poll(()=>fixture.commands.map(command=>command.action_id)).toEqual(["use-printed"]);
});

test("Meridian pins a planeswalker with live and unavailable loyalty abilities", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const karn = { id: "walker", n: "Karn", t: "Legendary Planeswalker — Karn", ctr: { loyalty: 4 },
    activation_rows: [
      {ref:"ab0",cost:"+1",text:"+1: Make a Construct.",effect:"Make a Construct."},
      {ref:"ab1",cost:"0",text:"0: Draw a card.",effect:"Draw a card."},
      {ref:"ab2",cost:"−X",text:"−X: Exile a permanent.",effect:"Exile a permanent.",
        queueable:false,reason:"No legal target selection"},
    ],
    o: "+1: Make a Construct.\n0: Draw a card.\n−X: Exile a permanent." };
  const decision: Decision = {
    id: "activate-karn", kind: "priority", actor: "A", sim: 0, allow: ["activate", "pass"], cap: "example", ctx: {},
    legal_actions: [{ id: "pass", action: "pass" },
      { id: "plus", action: "activate", source: karn.id, ability: "ab0", label: "Karn — Make a Construct.", cost_summary: { loyalty: 1 } },
      { id: "zero", action: "activate", source: karn.id, ability: "ab1", label: "Karn — Draw a card.", cost_summary: { loyalty: 0 } }],
  };
  await fixture.publish(decision, "active", [], [karn]);
  const walker = page.getByRole("button", { name: "Inspect Karn", exact: true });
  await expect(walker.getByRole("img", { name: "4 loyalty" })).toBeVisible();
  await walker.focus();
  await page.keyboard.press("Enter");
  const picker = page.getByRole("region", { name: "Card viewer", exact: true });
  await expect(picker.getByRole("img", { name: "Plus 1 loyalty" })).toBeVisible();
  await expect(picker.getByRole("img", { name: "Zero loyalty" })).toBeVisible();
  await expect(picker.getByRole("button", { name: /Minus X loyalty/ })).toBeDisabled();
  const unavailable = picker.getByRole("button", { name: /Minus X loyalty/ });
  await expect(unavailable.locator(".ability-disabled-reason")).toBeHidden();
  await unavailable.hover();
  await expect(unavailable.locator(".ability-disabled-reason")).toHaveText("No legal target selection");
  await expect(unavailable.locator(".ability-disabled-reason")).toBeVisible();
  await captureChoiceDock(page, "meridian-loyalty-abilities");
  expect(fixture.commands).toHaveLength(0);
  await picker.getByRole("button", { name: /Zero loyalty/ }).click();
  await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["zero"]);
});

test("@T32 Meridian taps a selected quantity from 500 equivalent mana creatures", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const cards = Array.from({ length: 500 }, (_, index) =>
    ({ id: "elf-" + index, n: "Llanowar Elves", cid: "llanowar", t: "Creature", p: 1, q: 1 }));
  await fixture.publish({
    id: "choose-mana-group", kind: "priority", actor: "A", sim: 0, allow: ["activate", "pass"], cap: "example", ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }, ...cards.map(({ id }) => ({
      id: "activate:" + id, action: "activate", ability: "tap-for-green", label: "Add green mana", source: id,
      mana_ability: true, bulk_mana: true, cost_summary: { tap: 1 },
    }))],
  }, "active", [], [...cards, { ...cards[0], id: "other-elf", p: 2 }]);
  const board = page.getByTestId("own-battlefield");
  const group = board.locator('[data-scene-key="elf-0"]');
  await expect(board.getByRole("button", { name: "Inspect Llanowar Elves", exact: true })).toHaveCount(2);
  await group.focus();
  await page.keyboard.press("Enter");
  const picker = page.getByRole("dialog", { name: "Llanowar Elves ×500", exact: true });
  await expect(picker).toBeVisible();
  await expect(picker.getByRole("button", { name: "All 500", exact: true })).toBeVisible();
  await expect(picker.getByRole("button", { name: "Llanowar Elves", exact: true })).toHaveCount(0);
  const quantity = picker.getByRole("spinbutton", { name: "Tap for mana" });
  await quantity.fill("137");
  await quantity.press("ArrowUp");
  await expect(quantity).toHaveValue("138");
  await picker.getByRole("button", { name: "Decrease Tap for mana" }).click();
  await quantity.press("Enter");
  await expect(quantity).toHaveValue("137");
  expect(fixture.commands).toHaveLength(0);
  await captureChoiceDock(page, "meridian-pick-mana-quantity");
  await picker.getByRole("button", { name: "Tap 137", exact: true }).click();
  await expect.poll(() => fixture.commands.length).toBe(1);
  expect(fixture.commands[0].choices.mana_group_refs).toEqual(cards.slice(0, 137).map(card => card.id));
});

test("@browser-lifecycle @T32 steps divided damage within the current X and leaves confirmation explicit", async ({ page }) => {
  await quietTable(page);
  const fixture = await table(page, {}, "A", "/tabletop");
  await fixture.publish(modal("amount-selection", [
    { name: "x", control: "integer", label: "X", minimum: 4, maximum: 7, required: true },
    { name: "targets", control: "targets", label: "Damage targets", required: true, schema: {
      groups: [{ id: "target", min: 2, max: 2, categories: ["player"], legal_refs: ["B", "D"] }],
      damage_allocation: { schema_version: 2, amount: { kind: "x", increment: 0, double_from: null } },
    } },
  ], "divide_damage"), "active", [], [], []);
  const panel = page.getByTestId("decision-panel");
  await panel.getByTestId("choice-target-B").check();
  await panel.getByTestId("choice-target-D").check();
  const amount = panel.getByRole("spinbutton", { name: "X", exact: true });
  const damage = panel.getByRole("group", { name: "Divide 4 damage", exact: true });
  const first = damage.getByRole("spinbutton", { name: "Seat B", exact: true });
  const second = damage.getByRole("spinbutton", { name: "Seat D", exact: true });
  const confirm = panel.getByTestId("submit-choice");
  async function wheel(input: typeof first, deltas: number[], other: WheelEventInit = {}) {
    return input.evaluate((node, { deltas, other }) => deltas.map(deltaY =>
      !node.dispatchEvent(new WheelEvent("wheel", { deltaY, bubbles: true, cancelable: true, ...other }))
    ), { deltas, other });
  }
  await expect(first).toHaveValue("3");
  await expect(second).toHaveValue("1");
  await first.focus();
  expect(await wheel(first, [-100])).toEqual([false]);
  expect(await wheel(second, [-100])).toEqual([false]);
  await expect(first).toHaveValue("3");
  await damage.getByRole("button", { name: "Decrease Seat B" }).click();
  await expect(damage.getByRole("status")).toHaveText("1 remaining");
  await second.focus();
  expect(await wheel(second, [-40, -35, -25])).toEqual([true, true, true]);
  await expect(second).toHaveValue("2");
  expect(await wheel(second, [100], { ctrlKey: true })).toEqual([false]);
  expect(await wheel(second, [-100])).toEqual([false]);
  await expect(second).toHaveValue("2");
  await second.press("ArrowDown");
  await expect(second).toHaveValue("1");
  await expect(damage.getByRole("status")).toHaveText("1 remaining");
  await confirm.click();
  await expect(panel.getByRole("alert")).toContainText("use exactly 4 damage");
  expect(fixture.commands).toHaveLength(0);

  await amount.fill("5");
  const adjusted = panel.getByRole("group", { name: "Divide 5 damage", exact: true });
  await expect(adjusted.getByRole("spinbutton", { name: "Seat B", exact: true })).toHaveValue("4");
  await expect(adjusted.getByRole("spinbutton", { name: "Seat D", exact: true })).toHaveValue("1");
  await expect(adjusted.getByRole("status")).toHaveText("0 remaining");
  await amount.press("Enter");
  expect(fixture.commands).toHaveLength(0);
  await confirm.click();
  await expect.poll(() => fixture.commands.length).toBe(1);
  expect(fixture.commands[0].choices).toEqual({
    x: 5, targets: { target: ["B", "D"] }, damage_allocation: { B: 4, D: 1 },
  });
});

test.describe("Meridian touch quantity controls", () => {
  test.use({ hasTouch: true });

  test("@browser-lifecycle @T32 keeps loop offers and clock changes behind their confirmation buttons", async ({ page }) => {
    const fixture = await table(page, {}, "A", "/tabletop");
    await fixture.publish(null);
    const loop: DetectedLoop = {
      id: "quantity-loop", revision: 1, proposer: "A", target: "B", max_repeats: 7,
      repeat_count: null, responses: {}, stage: "offer", held: [],
    };
    fixture.showLoop(loop);
    const prompt = page.getByTestId("detected-loop");
    await prompt.getByRole("button", { name: "Decrease Repeat count" }).tap();
    await expect(prompt.getByRole("spinbutton", { name: "Repeat count" })).toHaveValue("6");
    expect(fixture.loopResponses).toHaveLength(0);
    await prompt.getByRole("button", { name: "Offer shortcut" }).tap();
    await expect.poll(() => fixture.loopResponses).toEqual([{ id: loop.id, repeat_count: 6, approve_interval: true }]);
    fixture.showLoop(null);
    await fixture.publish(null);

    const changes: unknown[] = [];
    await page.route("**/api/v1/games/*/turn-clock", route => {
      changes.push(route.request().postDataJSON());
      return route.fulfill({ json: { ok: true } });
    });
    await page.getByTestId("open-game-menu").tap();
    await page.getByText("Turn clock", { exact: true }).tap();
    const duration = page.getByRole("spinbutton", { name: "Turn length (seconds)" });
    await page.getByRole("button", { name: "Increase Turn length (seconds)" }).tap();
    await expect(duration).toHaveValue("91");
    await duration.press("Enter");
    expect(changes).toHaveLength(0);
    await page.getByRole("button", { name: "Enable turn clock" }).tap();
    await expect.poll(() => changes).toEqual([{ operation: "configure", expected_turn_sequence: 1, duration_seconds: 91 }]);
  });
});

test("@browser-rules @T03 keeps commanders beside a centered physical hand and highlights only castable ones", async ({page}) => {
  test.slow();
  await quietTable(page);
  await page.setViewportSize({width:1366,height:768});
  const fixture = await table(page,{autoPass:false},"A","/tabletop");
  const hand = Array.from({length:7}, (_,i)=>({id:"H"+i,n:"Forest",t:"Basic Land"}));
  const cmd = [{id:"A13",n:"First partner",cmd:1},{id:"A16",n:"Second partner",cmd:1}];
  const ex = [{id:"E7",n:"Return from exile"}], gy = [{id:"G7",n:"Return from graveyard"}];
  const root=page.getByTestId("tabletop-hand");
  const left=root.locator('[data-zone-offer="cmd"]');
  const right=root.locator('[data-zone-offer]:not([data-zone-offer="cmd"])');
  const cards=root.locator("[data-fan-entry]");
  const show=async(id:string, count:number, extras=false)=>{
    fixture.setLocalZones({hand_n:hand.length,cmd,gy,ex});
    const casts=[...cmd.slice(0,count),...(extras?[...gy,...ex]:[])];
    await fixture.publish({id,kind:"priority",actor:"A",cap:"sample",sim:0,ctx:{},allow:["activate","cast","pass"],
      legal_actions:[{id:"pass",action:"pass"},...casts.map(card=>({id:"cast:"+card.id,action:"cast",card:card.id,
        from:card.id==="E7"?"exile":card.id==="G7"?"graveyard":"command"})),
        ...(count===0?[{id:"activate:A13",action:"activate",source:"A13",from:"command"}]:[])]},
      "active",[],[],[],hand);
    await expect(left).toHaveCount(cmd.length);
    await expect(root.locator('[data-zone-offer="cmd"][data-playable]')).toHaveCount(count);
    await expect(root.locator('[data-zone-offer="cmd"][data-castable]')).toHaveCount(count);
    await expect(root.locator('[data-zone-offer="cmd"]:not([data-playable])')).toHaveCount(cmd.length - count);
    await expect(right).toHaveCount(extras?2:0);
    await expect(root).toHaveAttribute("data-hand-count","7");
    await expect(cards).toHaveCount(7);
    await expect(root.locator('[data-fan-entry^="A"]')).toHaveCount(0);
    // Compare one paint. Independent boundingBox calls can span the entire
    // rail transition (and multiple expensive software-rendered frames).
    await expect.poll(() => root.evaluate((hand, { count, extras }) => {
      const cards = hand.querySelectorAll("[data-fan-entry]");
      const leaders = hand.querySelectorAll('[data-zone-offer="cmd"]');
      const others = hand.querySelectorAll('[data-zone-offer]:not([data-zone-offer="cmd"])');
      if (cards.length !== 7 || leaders.length !== count || others.length !== (extras ? 2 : 0)) return false;
      const first = cards[0].getBoundingClientRect(), last = cards[6].getBoundingClientRect();
      if (!first.width || !last.width || Math.abs((last.right + first.left - innerWidth) / 2) > 2) return false;
      const leader = leaders[leaders.length - 1]?.getBoundingClientRect();
      const other = others[0]?.getBoundingClientRect();
      return (!leader || (leader.width > 0 && leader.right <= first.left && first.left - leader.right < 45))
        && (!other || (other.width > 0 && last.right <= other.left));
    }, { count: cmd.length, extras })).toBe(true);
  };
  await show("available",1,true);
  const start=async()=>{
    const from=(await left.first().boundingBox())!;
    const field=(await page.getByTestId("own-battlefield").boundingBox())!;
    await page.mouse.move(from.x+from.width*.35, from.y+from.height*.65);
    await page.mouse.down();
    await page.mouse.move(field.x+field.width*.55,field.y+field.height*.38,{steps:5});
    await expect(root.locator('[data-dragging]')).toHaveCount(1);
    await expect(page.locator("[data-drop-ready]")).toBeVisible();
  };
  await start();
  await show("revoked",0);
  await page.mouse.up();
  expect(fixture.commands).toHaveLength(0);
  await show("partners",2);
  await left.first().click({position:{x:20,y:35}});
  expect(fixture.commands).toHaveLength(0);
  await start();
  await page.mouse.up();
  await expect.poll(()=>fixture.commands.map(x=>x.action_id)).toEqual(["cast:A13"]);
});

test("Meridian keeps the hand centered until offers need the space and moves tapped lands aside", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false, autoMana: false }, "A", "/tabletop");
  const hand = Array.from({ length: 5 }, (_, index) => ({ id: "hand-" + index, n: "Hand card " + (index + 1) }));
  const lands = [{ id: "forest", n: "Forest", t: "Basic Land — Forest" }, { id: "swamp", n: "Swamp", t: "Basic Land — Swamp" }];
  const offer = { id: "green-mana", action: "activate", source: "forest", from: "battlefield", mana_ability: true,
    label: "Add green mana", cost_summary: { tap: 1 } };
  async function publish(extra: number, tapped = false) {
    const ex = Array.from({ length: extra }, (_, index) => ({ id: "ex-" + index, n: "Exiled card " + index }));
    fixture.setLocalZones({ ex, ex_n: ex.length, hand_n: hand.length });
    await fixture.publish({
      id: "mana-and-hand-" + extra + "-" + tapped, kind: "priority", actor: "A", sim: 0,
      allow: ["activate", "cast", "pass"], cap: "example", ctx: {},
      legal_actions: [{ id: "pass", action: "pass" }, ...(tapped ? [] : [offer]), ...ex.map(card =>
        ({ id: "cast:" + card.id, action: "cast", card: card.id, from: "exile" }))],
    }, "active", [], [{ ...lands[0], tap: tapped ? 1 : 0 }, lands[1]], [], hand);
  }
  const handCards = page.getByRole("group", { name: "Hand cards", exact: true }).getByRole("button");
  async function handCenter() {
    const [left, right] = await Promise.all([handCards.first().boundingBox(), handCards.last().boundingBox()]);
    return (left!.x + right!.x + right!.width) / 2;
  }
  await publish(0);
  await expect.poll(handCenter).toBeCloseTo(683, 0);
  await publish(1);
  await expect.poll(handCenter).toBeCloseTo(683, 0);
  await publish(15);
  await expect.poll(handCenter).toBeLessThan(675);
  const forest = page.locator('[data-scene-key="forest"]');
  const forestBox = (await forest.boundingBox())!;
  const swampBox=(await page.locator('[data-scene-key="swamp"]').boundingBox())!;
  expect(forestBox.x+forestBox.width/2).toBeLessThan(swampBox.x);
  const handBox = (await handCards.first().boundingBox())!;
  expect(forestBox.y + forestBox.height).toBeLessThan(handBox.y);
  await page.mouse.click(forestBox.x + forestBox.width / 2, forestBox.y + forestBox.height / 2);
  expect(fixture.commands).toHaveLength(0);
  await expect(page.getByTestId("pinned-permanent")).toBeVisible();
  await page.mouse.dblclick(forestBox.x + forestBox.width / 2, forestBox.y + forestBox.height / 2);
  await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["green-mana"]);
  await expect(page.getByTestId("pinned-permanent")).toHaveCount(0);
  await publish(1, true);
  const local = page.getByTestId("own-battlefield");
  await expect(local.getByRole("group", { name: "Untapped lands", exact: true })).toBeVisible();
  await expect(local.getByRole("group", { name: "Tapped lands", exact: true })).toBeVisible();
  await expect(forest).toHaveAttribute("data-tapped", "true");
  expect((await forest.boundingBox())!.x).toBeGreaterThan((await page.locator('[data-scene-key="swamp"]').boundingBox())!.x);
  await page.mouse.move(540, 475);
  await captureChoiceDock(page, "meridian-separated-manual-lands");
});

test("@browser-lifecycle @T15 retires a focused opponent using only the public elimination", async ({ page }, info) => {
  await quietTable(page);
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const card = { id: "B92", n: "Departed Relic", t: "Artifact" };
  const decision: Decision = { id: "watching-priority", kind: "priority", actor: "A", cap: "cap:retirement",
    allow: ["pass"], ctx: {}, sim: 0, legal_actions: [{ id: "pass", action: "pass" }] };
  await fixture.publish(decision, "active", [], [], [card]);
  const field = page.getByTestId("meridian-field");
  const opponent = field.getByRole("button", { name: /^Seat B,/ });
  await opponent.focus();
  await expect(opponent).toBeFocused();
  await page.evaluate(() => {
    const seats: string[] = [];
    (window as Window & { retiredSeats?: readonly string[] }).retiredSeats = seats;
    new MutationObserver(records => {
      for (const record of records) for (const node of record.addedNodes) {
        if (node instanceof HTMLElement && node.dataset.retiringSeat) seats.push(node.dataset.retiringSeat);
      }
    }).observe(document.body, { childList: true, subtree: true });
  });
  fixture.setOpponentEliminated(true);
  fixture.showMotionEvents([{ id: 1, a: "B", c: "player.eliminated", s: "Seat B conceded.", pub: true }]);
  await fixture.publish(decision, "active", [], [], []);
  const out = field.locator('[data-out-seat="B"]');
  await expect(out).toContainText("Out");
  await expect(out).toBeFocused();
  await expect(opponent).toHaveCount(0);
  await expect(field.locator('[data-card-ref="B92"]')).toHaveCount(0);
  await expect(field.locator('[data-retiring-seat="B"]')).toHaveCount(0);
  const recorded = await page.evaluate(() => (window as Window & { retiredSeats?: readonly string[] }).retiredSeats);
  expect(recorded).toEqual(["B"]);
  await expect(page.getByTestId("action-pass")).toBeEnabled();
  await page.getByTestId("action-pass").press("Enter");
  await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["pass"]);

  await fixture.reconnect();
  await fixture.publish(null, "active", [], [], []);
  await expect(out).toBeVisible();
  expect(await page.evaluate(() => (window as Window & { retiredSeats?: readonly string[] }).retiredSeats)).toEqual(["B"]);

  await page.emulateMedia({ reducedMotion: "reduce" });
  fixture.setOpponentEliminated(false);
  await fixture.publish(null, "active", [], [], [card]);
  await expect(out).toHaveCount(0);
  fixture.setOpponentEliminated(true);
  fixture.showMotionEvents([{ id: 2, a: "B", c: "player.eliminated", s: "Seat B left.", pub: true }]);
  await fixture.publish(null, "active", [], [], []);
  await expect(out).toBeVisible();
  expect(await page.evaluate(() => (window as Window & { retiredSeats?: readonly string[] }).retiredSeats)).toEqual(["B"]);
  await info.attach("opponent-retirement", { contentType: "application/json", body: JSON.stringify(recorded) });
});

test("@browser-lifecycle @T15 revokes departed pilot controls and follows survivors until verified rewind", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "B", "/tabletop");
  const hand = [{ id: "A91", n: "Private Card", t: "Sorcery" }];
  const foe = [{ id: "B25", n: "Surviving Relic", t: "Artifact" }];
  const decision: Decision = { id: "private-priority", kind: "priority", actor: "A", cap: "cap:private",
    allow: ["pass"], ctx: {}, sim: 0, legal_actions: [{ id: "pass", action: "pass" }] };
  await fixture.publish(decision, "active", [], [], foe, hand);
  const field = page.getByTestId("meridian-field");
  const privateHand = page.getByTestId("tabletop-hand");
  await expect(privateHand.getByRole("button", { name: /Private Card/ })).toBeVisible();
  await page.getByTestId("action-pass").focus();

  fixture.setLocalZones({ in: 0 }); // An intermediate accepted packet still says pilot, with stale private data.
  fixture.showMotionEvents([{ id: 2, a: "A", c: "player.eliminated", s: "Seat A conceded.", pub: true }]);
  await fixture.publish(decision, "active", [], [], foe, hand, undefined, false);
  await expect(page.getByText("Synchronizing the public table…")).toBeVisible();
  await expect(privateHand).toHaveCount(0);
  await expect(page.getByTestId("action-pass")).toHaveCount(0);
  await expect(page.getByTestId("watch-mode")).toHaveCount(0);

  fixture.watchAsConceded(true);
  await fixture.publish(null, "active", [], [], foe);
  await expect(page.getByTestId("watch-mode")).toBeVisible();
  const spectator = page.getByRole("group", { name: "Spectator board", exact: true });
  await expect(spectator.locator('[data-out-seat="A"]')).toBeVisible();
  await expect(field.locator("[data-retiring-seat]")).toHaveCount(0);
  await expect(page.getByText("Private Card", { exact: true })).toHaveCount(0);
  const follow = spectator.getByLabel("Board view", { exact: true });
  await expect(follow).toBeFocused();
  await follow.selectOption("B");
  await expect(field.getByTestId("player-B")).toBeVisible();
  await expect(field.getByTestId("player-C")).toHaveCount(0);

  fixture.restoreRewind({
    id: "rewind-elimination", status: "complete", timeline_id: "rewind-elimination", from_revision: 12, from_turn: 5, proposer: "B",
    target: { command: 7, revision: 7, turn: 3, seat: "A", active_seat: "B", phase: "precombat_main",
      step: "main", decision: "priority", action: "pass", resolved: [] },
    voters: [{ seat: "B", name: "Other player" }], votes: { B: true },
  });
  fixture.setLocalZones({});
  fixture.watchAsConceded(false);
  await fixture.publish(null, "paused", [], [], foe, hand);
  await expect(page.getByTestId("watch-mode")).toHaveCount(0);
  await expect(page.locator('[data-out-seat="A"]')).toHaveCount(0);
  await expect(privateHand.getByRole("button", { name: /Private Card/ })).toBeVisible();
  await expect(field.getByTestId("player-C")).toBeVisible();
  await expect(page.getByTestId("game-status")).toHaveText("Paused");
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-rules @T15 distinguishes destruction, sacrifice, and signed board updates", async ({ page }, info) => {
  await page.clock.install();
  await quietTable(page);
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const walker = { id: "walker", n: "Walking Planeswalker", t: "Legendary Planeswalker", ctr: { loyalty: 4 } };
  const dead = { id: "dead", n: "Relic", t: "Artifact" };
  const sac = { id: "sac", n: "Sacrificed Relic", t: "Artifact" };
  const survivor = { id: "survivor", n: "Relic that remains", t: "Artifact" };
  const hidden = { id: "concealed", n: "?", t: "Creature", fd: 1 };
  const priority = (id: string): Decision => ({
    id, kind: "priority", actor: "A", sim: 0, allow: ["pass"], cap: "cap:" + id, ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }],
  });
  fixture.setLocalZones({ life: 40, poison: 0, lib_n: 91, gy: [] });
  await fixture.publish(priority("initial"), "active", [], [walker, dead, sac, survivor, hidden], []);
  const field = page.getByTestId("meridian-field");
  const passes = page.getByTestId("action-pass");
  await expect(field.locator("[data-scene-key='dead']")).toBeVisible();
  await page.evaluate(() => {
    const samples: Array<{ kind: string; ref?: string; pile?: string; text: string; ready: boolean }> = [];
    const runtime = window as Window & { outcomeSamples?: typeof samples; departureCauses?: string[] };
    runtime.departureCauses = [];
    runtime.outcomeSamples = samples;
    new MutationObserver(records => {
      for (const change of records) for (const node of change.addedNodes) {
        if (!(node instanceof HTMLElement) || !node.dataset.outcome) continue;
        const pass = document.querySelector<HTMLButtonElement>('[data-testid="action-pass"]');
        samples.push({ kind: node.dataset.outcome, ref: node.dataset.outcomeRef,
          pile: node.dataset.outcome === "transfer"
            ? node.dataset.outcomeFrom + "→" + node.dataset.outcomeTo + ":" + node.dataset.outcomeTravel
            : node.dataset.outcomePile,
          text: node.textContent ?? "", ready: pass?.disabled === false });
        if (node.dataset.outcome === "transfer") {
          const frames = (node.getAnimations()[0]?.effect as KeyframeEffect)?.getKeyframes() ?? [];
          if (frames[0]?.transform !== frames.at(-1)?.transform) {
            runtime.departureCauses?.push(node.dataset.outcomeRef + ":" + node.dataset.cause);
          }
        }
      }
    }).observe(document.body, { childList: true, subtree: true });
  });
  const samples = () => page.evaluate(() => (window as Window & {
    outcomeSamples?: Array<{ kind: string; ref?: string; pile?: string; text: string; ready: boolean }>
  }).outcomeSamples ?? []);

  fixture.setLocalZones({ life: 35, poison: 1, lib_n: 89, gy: [dead, sac, { id: "mill1", n: "Milled" }, { id: "mill2", n: "Milled" }] });
  fixture.showMotionEvents([
    { id: 1, a: "B", c: "permanent.destroyed", s: "", pub: true, motion: { v: 1, kind: "depart", ref: "dead", seat: "A", to: "gy" } },
    { id: 2, a: "A", c: "zone.move", s: "", pub: true, motion: { v: 1, kind: "depart", ref: "sac", seat: "A", to: "gy" } },
    { id: 3, a: "B", c: "permanent.destroyed", s: "", pub: true, motion: { v: 1, kind: "depart", ref: "concealed" } },
    { id: 4, a: "B", c: "card.mill", s: "", pub: true, motion: { v: 1, kind: "mill", seat: "A", count: 2 } },
    { id: 5, a: "A", c: "cost.sacrifice", s: "", pub: true, cards: [sac] },
  ]);
  await publishOnFreshFrames(page, () => fixture.publish(priority("settled"), "active", [], [{ ...walker, ctr: { loyalty: 2 } }, survivor], []));
  await expect(field.locator('[data-scene-key="dead"]')).toHaveCount(0);
  await expect(field.locator('[data-player-ref="A"] strong')).toHaveText("35");
  await expect(field.getByTestId("zone-A-graveyard")).toHaveAccessibleName("Graveyard 4");
  await expect.poll(async () => (await samples()).map(cue => [cue.kind, cue.ref, cue.pile, cue.text, cue.ready])).toEqual([
    ["values", undefined, undefined, "−5 life+1 poison", true],
    ["values", "walker", undefined, "−2 loyalty", true],
    ["transfer", "dead", "bf→gy:true", "Relic", true],
    ["transfer", "sac", "bf→gy:true", "Sacrificed Relic", true],
    ["mill", undefined, undefined, "", true],
  ]);
  expect(await page.evaluate(() => (window as Window & { departureCauses?: string[] }).departureCauses))
    .toEqual(["dead:destroy", "sac:sacrifice"]);
  await expect(field.locator('[data-scene-key="survivor"]')).toBeVisible();
  await passes.press("Enter");
  await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["pass"]);
  await expect(field.locator("[data-outcome]")).toHaveCount(0);

  await page.emulateMedia({ reducedMotion: "reduce" });
  await fixture.publish(priority("baseline"), "active", [], [walker], []);
  fixture.setLocalZones({ life: 37, poison: 1, lib_n: 89, gy: [dead] });
  fixture.showMotionEvents([]);
  await fixture.publish(priority("gain"), "active", [], [walker], []);
  await expect(field.getByText("+2 life", { exact: true }).last()).toBeAttached();
  await expect.poll(samples).toContainEqual({ kind: "values", ref: undefined, pile: undefined, text: "+2 life", ready: true });
  await info.attach("outcome-motion", { contentType: "application/json", body: JSON.stringify(await samples()) });
});

for (const viewport of [{ width: 390, height: 680 }, { width: 960, height: 540 }]) {
  test("@browser-lifecycle @T18 keeps the compact table playable by keyboard at " + viewport.width, async ({ page }) => {
    await page.setViewportSize(viewport);
    await page.emulateMedia({ reducedMotion: "reduce" });
    const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
    const hand = Array.from({ length: 30 }, (_, index) => ({
      id: "AH" + (index + 1), n: "Hand card " + (index + 1), t: "Artifact", m: "{1}",
    }));
    const permanent = (seat: string) => [{ id: seat + "1", n: "Seat " + seat + " Relic", t: "Artifact" }];
    const piles = { lib_n: 87, gy: [], ex: [] };
    fixture.setLocalZones({ ...piles, hand_n: hand.length });
    fixture.setAdditionalBoards({ C: { ...piles, life: 37, hand_n: 5, in: 1, bf: permanent("C") },
      D: { ...piles, life: 38, hand_n: 6, in: 1, bf: permanent("D") } });
    const priority = (id: string): Decision => ({
      id, kind: "priority", actor: "A", sim: 0, allow: ["pass"], cap: "cap:" + id, ctx: {},
      legal_actions: [{ id: "pass", action: "pass" }],
    });
    await fixture.publish(priority("compact"), "active", [], permanent("A"), permanent("B"), hand, piles);
    const field = page.getByTestId("meridian-field");
    const bar = page.getByRole("group", { name: "Board seats" });
    await expect(bar.getByRole("button")).toHaveCount(4);
    await expect(field.getByTestId("player-A")).toBeVisible();
    await expect(field.getByTestId("player-B")).toBeVisible();
    await expect(field.getByTestId("player-D")).toHaveCount(0);
    const seatD = bar.getByRole("button", { name: /^Seat D, 38 life/ });
    await seatD.press("Enter");
    await expect(seatD).toBeFocused();
    await expect(seatD).toHaveAttribute("aria-pressed", "true");
    await expect(field.getByTestId("player-D")).toBeVisible();
    await expect(field.getByTestId("player-B")).toHaveCount(0);

    const viewer = page.getByRole("button", { name: "Card viewer", exact: true });
    await viewer.press("Enter");
    const sheet = page.locator("#meridian-table-panel");
    await expect(sheet).toBeVisible();
    await expect(sheet).toBeFocused();
    await expect(sheet).toHaveAttribute("aria-label", "Card viewer panel");
    await page.keyboard.press("Escape");
    await expect(sheet).toBeHidden();
    await expect(viewer).toBeFocused();
    const history = page.getByRole("button", { name: "Activity and stack", exact: true });
    await history.press("Enter");
    await expect(sheet).toHaveAttribute("aria-label", "Activity and stack panel");
    const zones = page.getByRole("button", { name: "Zones", exact: true });
    await zones.press("Enter");
    await expect(sheet).toHaveAccessibleName("Zones panel");
    const grave = sheet.getByRole("region", { name: "Seat D zones" }).getByRole("button", { name: "Graveyard 0" });
    expect((await grave.boundingBox())?.height).toBeGreaterThanOrEqual(44);
    await page.keyboard.press("Escape");
    await expect(zones).toBeFocused();

    const first = page.getByRole("button", { name: /^Hand card 1,/ }).first();
    await page.getByRole("button", { name: "Hand", exact: true }).press("Enter");
    await expect(first).toBeFocused();
    await first.press("End");
    const last = page.getByRole("button", { name: /^Hand card 30,/ });
    await expect(last).toBeFocused();
    await expect(last).toBeInViewport();
    const fan = page.getByTestId("tabletop-hand");
    expect(await fan.locator("[data-fan-entry]").count()).toBeLessThanOrEqual(7);
    // The reorder announcement has a separate live region from the visible range.
    const range = fan.getByRole("status").filter({ hasText: /Showing / });
    await expect(range).toHaveCount(1);
    await expect(range).toContainText(/Showing .* through 30 of 30/);
    await expect(sheet).toBeHidden();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(viewport.width);
    const action = page.getByTestId("action-pass");
    await expect(action).toBeInViewport();
    await action.press("Enter");
    await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["pass"]);

    await fixture.publish(priority("widened"), "active", [], permanent("A"), permanent("B"), hand, piles);
    await seatD.focus();
    await page.setViewportSize({ width: 1366, height: 768 });
    await expect(bar).toHaveCount(0);
    await expect(field).toBeFocused();
    await expect(field.getByTestId("player-B")).toBeVisible();
    await expect(field.getByTestId("player-D")).toBeVisible();
  });
}

test.describe("Meridian touch", () => {
  test.use({ hasTouch: true });
  test("@T18 landscape waiting and active priority both fit after rotation", async ({page}) => {
    const f = await table(page,{autoPass:false},"A","/tabletop");
    const hand = [{id:"H3",n:"Forest",t:"Basic Land — Forest"}];
    const priority: Decision = {
      id:"dock", actor:"A", kind:"priority", sim:0, cap:"sample", ctx:{}, allow:["pass","play_land"],
      legal_actions:[{id:"pass",action:"pass"},{id:"play-land:H3",action:"play_land",card:"H3",from:"hand"}],
    };
    f.setLocalZones({ hand_n:1,lib_n:91 });
    f.showTurn("B","precombat_main","main",2);
    f.showPriority("B");
    await f.publish(null,"active",[],[],[],hand);
    const field=page.getByTestId("meridian-field");
    await expect(field.locator("canvas")).toHaveAttribute("data-environment",/.+/);
    const fits=()=>expect.poll(()=>page.evaluate(()=>{
      const doc=document.documentElement, shell=document.querySelector(".game-shell")!;
      return Math.max(doc.scrollHeight-innerHeight,doc.scrollWidth-innerWidth,shell.scrollHeight-shell.clientHeight);
    })).toBeLessThanOrEqual(1);
    for(const [width,height] of [[844,390],[390,844],[568,320]]){
      await page.setViewportSize({width,height});
      await expect(page.locator("[data-player-pair]")).toHaveCount(width>height?1:0);
      await expect(page.getByTestId("meridian-waiting-action")).toBeDisabled();
      await fits();
    }
    f.showTurn("A","precombat_main","main",3);
    f.showPriority("A");
    await f.publish(priority,"active",[],[],[],hand);
    const pass=page.getByTestId("action-pass");
    await expect(pass).toBeEnabled();
    await expect(pass).toBeInViewport({ratio:.99});
    await fits();
    expect(f.commands).toHaveLength(0);
    await pass.tap();
    await expect.poll(()=>f.commands.map(c=>c.action_id)).toEqual(["pass"]);
  });

  test("@T18 @T03 touch selection, paging and rotation preserve the exact hand card", async ({page}) => {
    await page.setViewportSize({width:320,height:568});
    const fixture = await table(page,{autoPass:false},"A","/tabletop");
    const hand = Array.from({length:8},(_,i)=>({id:"H"+i,n:"Forest "+i,t:"Basic Land — Forest"}));
    const priority: Decision = { id:"rotate",actor:"A",kind:"priority",sim:0,cap:"test",ctx:{},allow:["play_land","pass"],
      legal_actions:[{id:"pass",action:"pass"},{id:"play-land:H1",action:"play_land",card:"H1",from:"hand",label:"Play Forest 1"}] };
    fixture.setLocalZones({hand_n:hand.length,lib_n:90});
    await fixture.publish(priority,"active",[],[],[],hand);
    const field=page.getByTestId("meridian-field");
    await expect(field.locator("canvas")).toHaveAttribute("data-environment",/.+/);
    const action=page.getByTestId("action-pass");
    const entry=page.locator("[data-fan-entry=H1]");
    const next=page.getByRole("button",{name:"Later fan"});
    await next.tap();
    await expect(page.locator("[data-fan-entry=H7]")).toBeInViewport();
    await page.getByRole("button",{name:"Earlier fan"}).tap();
    await expect(page.locator("[data-fan-entry][data-raised]")).toHaveCount(0);
    await expect(entry).toBeInViewport({ratio:.97});
    // Rotation can send mouse pointerout after the user's touch ends.
    await page.mouse.move(315,562);
    await entry.tap();
    await expect(entry).toHaveAttribute("data-latched","true");
    // Check after pointerout and a completed frame, not just at pointerup.
    await expect.poll(()=>entry.evaluate(node=>{
      const face=node.querySelector("[data-fan-face]")!.getBoundingClientRect();
      const pager=document.querySelector('[data-fan-navigation="pages"]')!.getBoundingClientRect();
      return node.hasAttribute("data-latched") && face.bottom <= pager.top && face.top>=0;
    })).toBe(true);
    await page.setViewportSize({width:568,height:320});
    await expect(page.locator("[data-player-pair]")).toBeVisible();
    await expect(entry).toHaveAttribute("data-latched","true");
    await expect(action).toBeInViewport({ratio:.99});
    await expect.poll(()=>field.evaluate(node=>{
      const cluster=document.querySelector("[data-meridian-action-cluster]")!.getBoundingClientRect();
      const pager=document.querySelector('[data-fan-navigation="pages"]')!.getBoundingClientRect();
      const rows=[...node.querySelectorAll("[data-fan-entry], [data-zone-well]")];
      return rows.length>=9 && rows.every(r=>{
        const b=r.getBoundingClientRect();
        return b.top>=0&&b.bottom<=innerHeight+1 && (b.bottom<=cluster.top||b.right<=cluster.left)
          && (!r.hasAttribute("data-fan-entry")||b.left>=pager.right);
      });
    })).toBe(true);
    expect(fixture.commands).toHaveLength(0);
    await entry.locator("[data-fan-face]").tap();
    await expect.poll(()=>fixture.commands.map(c=>c.action_id)).toEqual(["play-land:H1"]);
  });

  test("@T18 @T09 landscape search keeps nine lands reachable and selection survives rotation", async ({page})=>{
    await page.setViewportSize({width:568,height:320});
    const fixture=await table(page,{autoPass:false},"A","/tabletop");
    const cards=["Badlands","Bayou","Blood Crypt","Dryad Arbor","Forest","Overgrown Tomb","Stomping Ground","Swamp","Taiga"]
      .map((n,i)=>({id:"A"+i,n,t:"Land"}));
    const decision=modal("fetchable",[{name:"search_cards",control:"refs",label:"Search results",
      minimum:0,maximum:1,options:cards.map(({id,n})=>({value:id,label:n}))}],"search");
    decision.kind="search.fetch";
    decision.ctx={...decision.ctx,preview_cards:cards,presentation:{source:"Verdant Catacombs",title:"Choose a Swamp or Forest card"},
      search_spec:{destination:"battlefield",selector:{subtypes_any:["Swamp","Forest"]}}};
    await fixture.publish(decision);
    const first=page.locator("[data-result=A0]");
    const panel=page.getByTestId("contextual-decision");
    await expect(first).toBeVisible();
    await expect.poll(()=>panel.locator("[data-result]").evaluateAll(items=>items.filter(el=>{
      const b=el.getBoundingClientRect();
      return b.height>=32 && b.top>0 && b.bottom<=innerHeight && el.contains(document.elementFromPoint(b.x+b.width/2,b.y+b.height/2));
    }).length)).toBe(9);
    const filters=panel.getByRole("button",{name:"Filters",exact:true});
    await filters.tap();
    const menus=panel.locator(".np-library-filters select");
    await expect(menus).toHaveCount(4);
    for(const menu of await menus.all()) await expect(menu).toBeInViewport({ratio:.99});
    await filters.tap();
    await first.tap();
    await expect(first).toHaveAttribute("aria-pressed","true");
    await page.setViewportSize({width:320,height:568});
    await expect(panel.locator("[data-grid-mode=cards]")).toBeVisible();
    await expect(first).toHaveAttribute("aria-pressed","true");
    await page.setViewportSize({width:568,height:320});
    await expect(panel.locator("[data-grid-mode=list]")).toBeVisible();
    await expect(first).toHaveAttribute("aria-pressed","true");
    const submit=page.getByTestId("submit-choice");
    await expect(submit).toBeInViewport({ratio:.99});
    expect(fixture.commands).toHaveLength(0);
    await submit.tap();
    await expect.poll(()=>fixture.commands.map(c=>c.choices)).toEqual([{search_cards:["A0"]}]);
  });

  test("@T09 Meridian can explicitly skip an optional target without skipping the payment", async ({ page }) => {
    await page.setViewportSize({width:568,height:320});
    const fixture=await table(page,{autoPass:false},"A","/tabletop");
    const {source,payer,target,decision}=fieldAbility("C93", true, 0);
    fixture.setAdditionalBoards({C:{life:40,in:1,bf:[target]}});
    await fixture.publish(decision,"active",[],[source,payer],[]);
    const field=page.getByTestId("meridian-field");
    const card=(ref:string)=>field.locator('[data-scene-key][data-card-ref="'+ref+'"]');
    await card(source.id).tap();
    await page.locator(".inline-activation").tap();
    const draft=page.getByTestId("public-action-draft");
    const skip=draft.getByRole("button",{name:"No target",exact:true});
    await expect(skip).toBeInViewport({ratio:.99});
    await skip.tap();
    await expect(card(payer.id)).toHaveAttribute("data-payment","eligible");
    await expect(page.getByTestId("submit-choice")).toBeDisabled();
    await card(payer.id).tap();
    const review=page.getByRole("dialog",{name:"Confirm ability"});
    await expect(review).toContainText("Target None");
    await expect(review).toContainText("Sacrifice Elvish Mystic");
    expect(fixture.commands).toHaveLength(0);
    await review.getByRole("button",{name:"Confirm"}).tap();
    await expect.poll(()=>fixture.commands.map(c=>c.action_id)).toEqual(["mark"]);
    expect(fixture.commands[0].choices?.cost_cards).toEqual([payer.id]);
    expect(JSON.stringify(fixture.commands[0].choices)).not.toContain(target.id);
  });

  test("@T08 @T18 Meridian finds paged targets and payments without accepting a choice", async ({ page }) => {
    await page.setViewportSize({width:568,height:320});
    const fixture = await table(page,{autoPass:false},"A","/tabletop");
    const {source, payer, target, decision} = fieldAbility("C93",true);
    const crowded = (seat: string) => [
      ...Array.from({length:33}, (_,i) => ({id:seat+(101+i),n:"Sentinel "+i,t:"Creature",p:1,q:2})),
      ...["Artifact","Enchantment","Planeswalker","Land","Land","Land"].map((t,i) =>
        ({id:seat+(200+i),n:t+" "+i,t})),
    ];
    const hand = Array.from({length:8},(_,i)=>({id:"H"+i,n:"Forest",t:"Land"}));
    const field = page.getByTestId("meridian-field");
    const card = (id: string) => field.locator('[data-scene-key][data-card-ref="'+id+'"]');
    const seat = (id: string) => page.locator('[data-compact-seat="'+id+'"]');
    const lane = (id: string) => field.locator('[data-lane="'+id+':creatures"]');
    const picker = (id: string) => lane(id).getByRole("combobox",{name:"Creatures page"});
    const draft = page.getByTestId("public-action-draft");
    const activate = async () => {
      await card(source.id).tap();
      await page.locator(".inline-activation").tap();
      await expect(card(target.id)).toHaveAttribute("data-eligible-target","true");
      await expect(seat("C")).toHaveAttribute("aria-pressed","true");
    };
    fixture.setAdditionalBoards({C:{life:40,in:1,bf:[...crowded("C"),target]}, D:{life:40,in:1,bf:[]}});
    fixture.setLocalZones({ hand_n:8,lib_n:52 });
    await fixture.publish(decision,"active",[],[source,...crowded("A"),payer],crowded("B"),hand);
    await expect(field).toHaveAttribute("data-field-renderer","webgl");
    await expect(seat("B")).toHaveAttribute("aria-pressed","true");
    // In a shallow lane, the first page shows the newest cards. Find the
    // original source before testing how the draft reveals later payments.
    if (!await card(source.id).count()) {
      const sourcePages = picker("A");
      await sourcePages.selectOption({ index: await sourcePages.locator("option").count() - 1 });
    }
    // A manually browsed page is restored when the draft is cancelled.
    await picker("B").selectOption("1");
    await activate();
    const last = await picker("C").inputValue();
    expect(Number(last)).toBeGreaterThan(1);
    await picker("C").selectOption("0");
    await expect(card(target.id)).toHaveCount(0);
    await expect(picker("C").locator("option:checked")).not.toContainText("target");
    await expect(picker("C").locator('option[value="'+last+'"]')).toContainText("1 target");
    await seat("B").tap();
    await expect(seat("C")).toHaveAttribute("data-eligible-seat","target");
    await draft.getByRole("button",{name:"Cancel"}).tap();
    await expect(picker("B")).toHaveValue("1");
    await expect(seat("C")).not.toHaveAttribute("data-eligible-seat",/.+/);
    await activate();
    const types=field.getByRole("combobox",{name:"Seat C permanent type"});
    await types.selectOption("1");
    await expect(card("C200")).toBeVisible();
    await expect(card(target.id)).toHaveCount(0);
    await types.selectOption("0");
    await expect(card(target.id)).toBeVisible();
    await expect(field.locator('[data-seat="C"] [data-lane="C:lands"]')).toBeVisible();
    // Inspecting the idle hand must not replace the pending target or
    // leave an enlarged card sitting over the only eligible creature.
    await page.setViewportSize({width:320,height:568});
    const tucked=field.locator("[data-tucked-hand]");
    await expect(tucked).toBeAttached();
    const toggle=page.locator("[data-hand-toggle]");
    for (const exit of ["button","keyboard"]) {
      await expect(toggle).toHaveAccessibleName("Hand");
      await toggle.tap();
      await expect(toggle).toHaveAccessibleName("Board");
      await expect(tucked.locator("[data-fan-entry]:focus")).toHaveCount(1);
      if (exit==="button") await toggle.tap();
      else await page.keyboard.press("Escape");
      await expect(toggle).toHaveAccessibleName("Hand");
      await expect(field).toBeFocused();
      await expect(card(target.id)).toHaveAttribute("data-eligible-target","true");
      expect(fixture.commands).toHaveLength(0);
    }
    await page.setViewportSize({width:568,height:320});
    await expect(page.locator("[data-player-pair]")).toBeVisible();
    await card(target.id).tap();
    await expect(card(payer.id)).toHaveAttribute("data-payment","eligible");
    await expect(card(source.id)).toBeVisible();
    await expect(card(target.id)).toHaveAttribute("data-targeted","true");
    await expect(seat("A")).toHaveAttribute("data-eligible-seat","payment");
    await expect(page.getByTestId("target-arrow-layer")).toHaveAttribute("data-arrow-count","1");
    await page.setViewportSize({width:390,height:844});
    await expect(page.locator("[data-player-pair]")).toHaveCount(0);
    await expect(card(payer.id)).toHaveAttribute("data-payment","eligible");
    await expect(card(target.id)).toHaveAttribute("data-targeted","true");
    await card(payer.id).tap();
    const review=page.getByRole("dialog",{name:"Confirm ability"});
    await expect(review).toContainText("Target Birds of Paradise");
    await expect(review).toContainText("Sacrifice Elvish Mystic");
    expect(fixture.commands).toHaveLength(0);
    await review.getByRole("button",{name:"Confirm"}).tap();
    await expect.poll(()=>fixture.commands.map(c=>c.action_id)).toEqual(["mark"]);
    expect(fixture.commands[0].choices).toEqual({cost_cards:[payer.id],targets:{creature:[target.id]}});
  });

  test("@browser-rules @T10 keeps crowded combat visible and redraws the chosen block", async ({page})=>{
    await page.setViewportSize({width:568,height:320});
    const f=await table(page,{autoPass:false},"A","/tabletop");
    const lane=(seat:string)=>Array.from({length:32},(_,i)=>({id:seat+(100+i),n:"Creature "+i,t:"Creature",p:2,q:2}));
    const source={id:"A92",n:"Baleful Strix",t:"Artifact Creature",p:1,q:1};
    const attackers=[{id:"C93",n:"Scrap Trawler",p:3,q:2},{id:"C94",n:"Junk Diver",p:1,q:1}]
      .map(c=>({...c,t:"Artifact Creature",attacking:1,tap:1}));
    f.setAdditionalBoards({C:{life:40,in:1,bf:[...lane("C"),...attackers]},D:{life:40,in:1,bf:[]}});
    f.showTurn("C","combat","declare_blockers",7);
    f.showCombat({atk:{C93:"A",C94:"A"},blk:{}});
    const decision:Decision={id:"crowded-block",actor:"A",kind:"combat.blockers",cap:"example",sim:0,allow:["block"],
      ctx:{attackers:["C93","C94"]},legal_actions:[{id:"block",action:"block",form:{v:1,fields:[{
        name:"blocks",control:"assignment_map",label:"Block",required:true,allow_none:true,
        rows:[{value:"A92",options:attackers.map(c=>({value:c.id,label:c.n}))}]
      }],submit_label:"Confirm blockers"}}]};
    await f.publish(decision,"active",[],[{...source,id:"A98"},...lane("A"),source],[]);
    const arrows=page.getByTestId("target-arrow-layer");
    const check=async(blocked:boolean)=>{
      await expect(arrows).toHaveAttribute("data-attack-arrow-count",blocked?"1":"2");
      await expect(arrows).toHaveAttribute("data-block-arrow-count",blocked?"1":"0");
      await expect(arrows).toHaveCSS("pointer-events","none");
    };
    const tap=async(ref:string)=>{
      const target=page.locator('[data-scene-key][data-card-ref="'+ref+'"]');
      await expect(target).toBeInViewport();
      const box=(await target.boundingBox())!;
      await page.touchscreen.tap(box.x+box.width/2,box.y+box.height/2);
    };
    await check(false);
    for(const [ref,blocked] of [["C93",true],["C93",false],["C94",true]] as const){
      await tap("A92");
      await tap(ref);
      await check(blocked);
    }
    expect(f.commands).toHaveLength(0);
    await page.getByRole("button",{name:"Confirm blockers",exact:true}).tap();
    await expect.poll(()=>f.commands.map(c=>c.choices)).toEqual([{blocks:{A92:"C94"}}]);
  });

  test("@T18 landscape targets leave life and zone counts clear through payment", async ({ page }) => {
    await page.setViewportSize({ width: 568, height: 320 });
    const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
    const { source, payer, target, decision } = fieldAbility("B03");
    const hand = Array.from({ length: 8 }, (_, i) => ({ id: "H" + i, n: "Forest", t: "Land" }));
    fixture.setLocalZones({ hand_n: hand.length, lib_n: 90, cmd: [] });
    await fixture.publish(decision, "active", [], [source, payer], [target], hand, { lib_n: 90, gy: [] });
    const card = (id: string) => page.locator('[data-scene-key][data-card-ref="' + id + '"]');
    await expect(page.locator("[data-player-pair]")).toBeVisible();
    await card(source.id).tap();
    await expect(page.getByTestId("action-pass")).toBeHidden();
    await page.locator(".inline-activation").tap();
    await card(target.id).tap();
    await expect(card(payer.id)).toHaveAttribute("data-payment", "eligible");
    const arrow = page.getByTestId("target-arrow-layer");
    await expect(arrow).toHaveAttribute("data-arrow-count", "1");
    await expect.poll(() => arrow.evaluate(node => {
      const canvas = node as HTMLCanvasElement;
      const ctx = canvas.getContext("2d")!;
      const factor = canvas.width / canvas.clientWidth;
      const overlapsInk = (rect: DOMRect) => {
        const pixels = ctx.getImageData(Math.round((rect.x + 1) * factor), Math.round((rect.y + 1) * factor),
          Math.max(1, Math.round((rect.width - 2) * factor)), Math.max(1, Math.round((rect.height - 2) * factor)));
        return pixels.data.some((v, i) => i % 4 === 3 && v > 140);
      };
      const labels = [...document.querySelectorAll("[data-player-pair] :is([data-meridian-plinth] strong, [data-zone-well] > b)")]
        .map(el => el.getBoundingClientRect()).filter(r => r.width && r.height);
      return labels.length >= 4 && !labels.some(overlapsInk);
    })).toBe(true);
    await card(payer.id).tap();
    const review = page.getByRole("dialog", { name: "Confirm ability" });
    await expect(review).toContainText("Target Birds of Paradise");
    await expect(review).toContainText("Sacrifice Elvish Mystic");
    await expect(review).toBeInViewport({ ratio: .99 });
    expect(fixture.commands).toHaveLength(0);
    await review.getByRole("button", { name: "Confirm" }).tap();
    await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["mark"]);
    expect(fixture.commands[0].choices).toEqual({ cost_cards: [payer.id], targets: { creature: [target.id] } });
  });

  test("@browser-lifecycle @T18 inspects a touched card before allowing its issued action", async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 680 });
    const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
    const activation: LegalAction = { id: "activate:A1:0", action: "activate", source: "A1", label: "Activate relic" };
    const priority: Decision = { id: "touch", actor: "A", kind: "priority", sim: 0, allow: ["pass", "activate"], cap: "cap",
      ctx: {}, legal_actions: [{ id: "pass", action: "pass" }, activation] };
    fixture.setLocalZones({ lib_n: 91, gy: [], ex: [], cmd: [] });
    await fixture.publish(priority, "active", [], [{ id: "A1", n: "Touch Relic", t: "Artifact" }]);
    const field = page.getByTestId("meridian-field");
    const relic = field.getByRole("button", { name: "Inspect Touch Relic" });
    await expect(relic).toBeVisible();
    await relic.scrollIntoViewIfNeeded();
    const position = (await relic.boundingBox())!;
    await page.touchscreen.tap(position.x + position.width / 2, position.y + position.height / 2);
    const sheet = page.locator("#meridian-table-panel");
    await expect(sheet).toHaveAccessibleName("Card viewer panel");
    const use = sheet.getByRole("button", { name: /^Activate relic/ });
    await expect(use).toBeEnabled();
    expect(fixture.commands).toHaveLength(0);
    await use.tap();
    // The initial touch inspects. Choosing this targetless ability commits once.
    await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual([activation.id]);
    await expect(page.getByRole("button", { name: "Activate", exact: true })).toHaveCount(0);
  });
});

test("@browser-lifecycle @T18 provides visible focus and working controls in forced colors", async ({ page }) => {
  await page.emulateMedia({ forcedColors: "active", reducedMotion: "reduce" });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const priority: Decision = { id: "contrast", kind: "priority", actor: "A", sim: 0, allow: ["pass"], cap: "cap", ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }] };
  const relic = { id: "A1", n: "Visible Relic", t: "Artifact" };
  fixture.setLocalZones({ lib_n: 90, cmd: [], gy: [], ex: [] });
  await fixture.publish(priority, "active", [], [relic]);
  const field = page.getByTestId("meridian-field");
  await expect(field).toHaveAttribute("data-field-renderer", "dom");
  await expect(field.getByRole("button", { name: "Retry 3D board" })).toHaveCount(0);
  await expect(field.locator("canvas")).toHaveCount(0);
  const card = field.getByRole("button", { name: "Inspect Visible Relic" });
  await card.focus();
  expect(await card.evaluate(node => getComputedStyle(node).outlineStyle)).toBe("solid");
  await expect(card).toHaveAccessibleName("Inspect Visible Relic");
  const action = page.getByTestId("action-pass");
  await action.focus();
  expect(await action.evaluate(node => getComputedStyle(node).outlineStyle)).toBe("solid");
  await action.press("Enter");
  await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["pass"]);
});

test("@browser-lifecycle @T19 @T34 keeps reduced-motion tables still across unchanged artwork status polls", async ({ page }) => {
  await page.emulateMedia({reducedMotion:"reduce"});
  await page.clock.install();
  await page.addInitScript(() => {
    const metrics = window as Window & { motionDraws?: number };
    metrics.motionDraws = 0;
    for (const method of ["drawElements", "drawArrays", "drawElementsInstanced", "drawArraysInstanced"] as const) {
      const draw = WebGL2RenderingContext.prototype[method];
      Object.defineProperty(WebGL2RenderingContext.prototype, method, {
        configurable: true,
        value: function (...args: unknown[]) {
          metrics.motionDraws!++;
          return Reflect.apply(draw, this, args);
        },
      });
    }
  });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  let statusReads = 0;
  await page.route("**/api/v1/games/*/artwork/status", route => {
    statusReads++;
    return route.fulfill({ json: { active: false, epoch: 1, owner_revision: "", approved_seats: [] } });
  });
  const field = page.getByTestId("meridian-field");
  await fixture.publish(null, "active", [], [{ id: "steady", n: "Steady Relic", t: "Artifact" }]);
  await expect(field.locator("canvas")).toBeVisible();
  // The simulation clock cannot advance an OffscreenCanvas worker. Require
  // the actual floor to mount before timing unchanged artwork polls.
  await expect(field.locator("canvas")).toHaveAttribute("data-environment", /.+/);
  await page.evaluate(() => new Promise<void>(done =>
    requestAnimationFrame(() => requestAnimationFrame(() => done()))));
  const draws = () => page.evaluate(() => (window as Window & { motionDraws?: number }).motionDraws ?? 0);
  await expect.poll(draws).toBeGreaterThan(0);
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1000));
  for (let interval = 0; interval < 2; interval++) {
    const prior = statusReads;
    await page.clock.runFor(5000);
    await expect.poll(() => statusReads).toBeGreaterThan(prior);
    await page.clock.runFor(100);
  }
  const settled = await draws();
  for (let interval = 0; interval < 2; interval++) {
    const prior = statusReads;
    await page.clock.runFor(5000);
    await expect.poll(() => statusReads).toBeGreaterThan(prior);
    await page.clock.runFor(100);
  }
  expect(await draws()).toBe(settled);
});

test("@browser-rules @T34 avoids deprecated rendering APIs and unsupported parallel compilation", async ({ page, browserName }) => {
  await page.clock.install();
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const warnings: string[] = [];
  page.on("console", message => {
    if (/THREE\.Clock|WEBGL_debug_renderer_info|KHR_parallel_shader_compile|X4000|Depth texture comparison requests/i.test(message.text())) warnings.push(message.text());
  });
  await page.addInitScript(() => {
    if (typeof WebGL2RenderingContext === "undefined") return;
    const prototype = WebGL2RenderingContext.prototype;
    const getExtension = prototype.getExtension;
    prototype.getExtension = function (this: WebGL2RenderingContext, name: string) {
      if (name === "KHR_parallel_shader_compile") return null;
      if (name === "WEBGL_debug_renderer_info") document.documentElement.dataset.debugRenderer = "requested";
      return getExtension.call(this, name);
    } as typeof getExtension;
  });
  const fixture = await table(page, {}, "A", "/tabletop");
  await fixture.publish(null, "active", [], [{ id: "A1", n: "Scout", t: "Creature", p: 1, q: 1 }]);
  const field = page.getByTestId("meridian-field");
  await expect(field).toHaveAttribute("data-field-renderer", "webgl");
  await expect(field.locator("canvas[data-environment]")).toBeVisible();
  // The particle warmup is deferred by 680 ms after the scene mounts.
  await page.clock.fastForward(1000);
  if (browserName === "firefox") await expect(page.locator("html")).not.toHaveAttribute("data-debug-renderer", "requested");
  expect(warnings).toEqual([]);
});

test("@browser-rules @T34 a crowded row makes room before its tokens materialize", async ({ page }, info) => {
  await page.clock.install();
  await page.setViewportSize({ width: 1920, height: 1080 });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const field = page.getByTestId("meridian-field");
  const previous = [1, 2, 3, 4].map(i => ({ id: "A" + i, n: "Unit " + i, t: "Creature", p: i, q: 2 }));
  const lands = Array.from({ length: 6 }, (_, i) => ({ id: "L" + i, n: "Plains", t: "Basic Land", tap: 1 }));
  const tokens = [1, 2, 3].map(i => ({ id: "T" + i, n: "Soldier " + i, t: "Creature", tok: 1, p: 2, q: 2 }));
  await fixture.publish(null, "active", [], [...previous, ...lands], []);
  await expect(field).toHaveAttribute("data-field-renderer", "webgl");
  await expect(field.locator("canvas[data-environment]")).toBeVisible();
  await field.evaluate(root => {
    const rows: number[][] = [];
    (window as Window & { entryRows?: number[][] }).entryRows = rows;
    function sample() {
      const cell = (ref: string) => root.querySelector<HTMLElement>('[data-scene-key="' + ref + '"]');
      const old = cell("A4"), first = cell("T1");
      if (!old || !first) return;
      const source = old.getBoundingClientRect(), next = first.getBoundingClientRect();
      rows.push([Math.round(source.left), Math.round(source.width), Math.round(next.left), Math.round(next.width),
        Number(first.style.opacity || 1), Number(cell("T3")?.style.opacity || 1)]);
    }
    new MutationObserver(sample).observe(root, { childList: true, attributes: true, attributeFilter: ["style"], subtree: true });
  });
  fixture.showMotionEvents([{ id: 5, c: "token.create", a: "A", s: "Created three tokens.", pub: true,
    entry_cues: { v: 1, cards: tokens.map(card => ({ ref: card.id, seat: "A" })) } }]);
  await publishOnFreshFrames(page, () => fixture.publish(null, "active", [], [...previous, ...tokens, ...lands], []));
  const read = () => page.evaluate(() => (window as Window & { entryRows?: number[][] }).entryRows!);
  await expect.poll(async () => (await read()).some(([, , , , first, last]) => first > 0 && last === 0)).toBe(true);
  await expect.poll(async () => (await read()).at(-1)?.[5]).toBe(1);
  const rows = await read();
  expect(new Set(rows.map(([x, width]) => x + "/" + width)).size).toBeGreaterThan(3);
  expect(rows.some(([, , , , opacity]) => opacity === 0)).toBe(true);
  expect(rows.filter(([x, width, left, , opacity]) => opacity > 0 && x + width > left + 7)).toEqual([]);
  await info.attach("crowded-row", { contentType: "application/json", body: JSON.stringify(rows) });
  expect(fixture.commands).toHaveLength(0);
});

for (const [style, reducedMotion] of [["neutral", "no-preference"], ["shatter", "no-preference"],
  ["frost", "no-preference"], ["frost", "reduce"]] as const) {
  test("@browser-rules @T34 presents confirmed arrivals with " + style + " and " + reducedMotion, async ({ page }, info) => {
    await page.clock.install();
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.emulateMedia({ reducedMotion });
    const shaderErrors: string[] = [];
    page.on("pageerror", error => shaderErrors.push(error.message));
    page.on("console", message => {
      if (message.type() === "error" && /shader|webgl/i.test(message.text())) shaderErrors.push(message.text());
    });
    const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
    const priority = (id: string): Decision => ({
      id, kind: "priority", actor: "A", sim: 0, allow: ["pass"], cap: "cap:" + id, ctx: {},
      legal_actions: [{ id: "pass", action: "pass" }],
    });
    const field = page.getByTestId("meridian-field"), pass = page.getByTestId("action-pass");
    const phase = { id: "phase", n: "Phased Relic", t: "Artifact", phased_out: 1 };
    const hidden = { id: "hidden", n: "?", t: "Creature", fd: 1 };
    await fixture.publish(priority("loading"), "active", [], [phase, hidden]);
    const menu = page.getByTestId("open-game-menu");
    await menu.click();
    await page.getByRole("button", { name: "Table settings", exact: true }).click();
    const settings = page.getByTestId("table-settings");
    await settings.locator(":scope > summary").click();
    await settings.getByLabel("Arrival effect").selectOption(style);
    await menu.click();
    // While materials compile the visible DOM bridge is temporary.
    // Measure the chosen renderer once the board has taken ownership.
    await expect(field.locator("[data-field-paint]")).not.toHaveAttribute("data-scene-loading", "true");
    if ((await field.getAttribute("data-field-renderer")) === "webgl") {
      await expect(field.locator("canvas")).toBeVisible();
    }
    fixture.showMotionEvents([]);
    await fixture.publish(priority("source"), "active", [], [phase, hidden]);
    const still = reducedMotion === "reduce" || await field.getAttribute("data-field-renderer") === "dom";
    await page.evaluate(() => {
      type Sample = { ref?: string; count?: string; mode?: string; style?: string; ready: boolean };
      const runtime = window as Window & { entries?: Sample[] };
      runtime.entries = [];
      new MutationObserver(records => {
        for (const change of records) for (const node of change.addedNodes) {
          if (!(node instanceof HTMLElement)) continue;
          const samples = node.matches("[data-arrival-ref]") ? [node] : [...node.querySelectorAll<HTMLElement>("[data-arrival-ref]")];
          for (const item of samples) runtime.entries?.push({
            ref: item.dataset.arrivalRef, count: item.dataset.arrivalCount, mode: item.dataset.arrivalMode,
            style: item.dataset.arrivalStyle,
            ready: document.querySelector<HTMLButtonElement>("[data-testid='action-pass']")?.disabled === false,
          });
        }
      }).observe(document.body, { childList: true, subtree: true });
    });
    const tokens = Array.from({ length: 36 }, (_, index) => ({ id: "T" + index, cid: "abcdef01", n: "Token", t: "Creature", tok: 1 }));
    const relic = { id: "arrival", n: "New Relic", t: "Artifact" };
    const more = { id: "other", n: "Other Relic", t: "Artifact" };
    const publish = [phase, hidden, ...tokens, relic, more];
    const event = { id: 1, c: "token.create", a: "A", s: "", pub: true, entry_cues: {
      v: 1, cards: [...tokens, relic, more, phase, hidden].map(card => ({ ref: card.id, seat: "A" })),
    } };
    fixture.showMotionEvents([event]);
    await publishOnFreshFrames(page, () => fixture.publish(priority("entered"), "active", [], publish.map(card =>
      card === phase ? { ...phase, phased_out: 0 } : card === hidden ? { ...hidden, n: "Revealed", fd: 0 } : card)));
    const entered = () => page.evaluate(() => (window as Window & { entries?: unknown[] }).entries);
    const expected = [
      { ref: "T0", count: "36", mode: still ? "still" : "scene", style, ready: true },
      { ref: relic.id, count: "1", mode: still ? "still" : "scene", style, ready: true },
      { ref: more.id, count: "1", mode: still ? "still" : "scene", style, ready: true },
    ];
    await expect.poll(entered).toEqual(expected);
    await expect(field.getByRole("button", { name: "Inspect New Relic" })).toBeVisible();
    await pass.press("Enter");
    await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["pass"]);
    await expect(field.locator("[data-arrival-ref]")).toHaveCount(0);
    fixture.showMotionEvents([event], false);
    await fixture.publish(priority("restored"), "active", [], publish);
    await expect(field.locator("[data-arrival-ref]")).toHaveCount(0);
    expect(await entered()).toEqual(expected);
    expect(shaderErrors).toEqual([]);
    await info.attach("arrivals", { contentType: "application/json", body: JSON.stringify(await entered()) });
  });
}

for (const reducedMotion of ["no-preference", "reduce"] as const) {
  test("@browser-rules @T15 follows proven stack arrivals with " + reducedMotion, async ({ page }, info) => {
    await quietTable(page);
    await page.clock.install();
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.emulateMedia({ reducedMotion });
    const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
    const priority = (id: string): Decision => ({
      id, kind: "priority", actor: "A", sim: 0, allow: ["pass"], cap: "cap:" + id, ctx: {},
      legal_actions: [{ id: "pass", action: "pass" }],
    });
    const spell = (id: string, n: string) => ({ id, n, ctl: "A", kind: "spell" });
    const old = [spell("S4", "Queued spell"), spell("S3", "Illegal target"), spell("S2", "Countered spell"), spell("S1", "New relic")];
    const played = { id: "played", n: "New relic", t: "Artifact" };
    const countered = { id: "countered", n: "Countered spell", t: "Instant" };
    const fizzle = { id: "fizzle", n: "Illegal target", t: "Instant" };
    const field = page.getByTestId("meridian-field"), pass = page.getByTestId("action-pass");
    fixture.setLocalZones({ gy: [], ex: [], life: 40, lib_n: 91 });
    await fixture.publish(priority("loading"), "active", old);
    await expect(field).toHaveAttribute("data-field-renderer", /webgl|dom/);
    await expect(page.getByTestId("stack-panel").locator("[data-stack-ref]")).toHaveCount(4);
    fixture.showMotionEvents([]);
    await fixture.publish(priority("source"), "active", old);
    await expect(pass).toBeEnabled();
    await page.evaluate(() => {
      type Sample = { stack?: string; outcome?: string; ref?: string; zone?: string; travel?: string;
        moving: boolean; label: string; ready: boolean; containsArt: boolean };
      const runtime = window as Window & { stackArrivalSamples?: Sample[] };
      runtime.stackArrivalSamples = [];
      new MutationObserver(records => {
        for (const change of records) for (const node of change.addedNodes) {
          if (!(node instanceof HTMLElement) || !node.dataset.stackCue) continue;
          const outline = node.querySelector<HTMLElement>("[data-stack-arrival]");
          if (!outline) continue;
          const animation = outline.getAnimations()[0]?.effect as KeyframeEffect | undefined;
          const frames = animation?.getKeyframes() ?? [];
          runtime.stackArrivalSamples?.push({
            stack: node.dataset.stackCueRef, outcome: node.dataset.stackCue, ref: outline.dataset.stackArrivalRef,
            zone: outline.dataset.stackArrival, travel: outline.dataset.stackArriving,
            moving: frames[0]?.left !== frames.at(-1)?.left || frames[0]?.top !== frames.at(-1)?.top,
            label: node.textContent ?? "", ready: document.querySelector<HTMLButtonElement>("[data-testid='action-pass']")?.disabled === false,
            containsArt: Boolean(node.querySelector("img")),
          });
        }
      }).observe(document.body, { childList: true, subtree: true });
    });
    const finish = (id: number, ref: string, c: string, card: string, zone: string, didNotResolve = false) => ({
      id, c, a: "A", s: "", pub: true,
      motion: { v: 1, kind: "stack", ref, arrival: { ref: card, seat: "A", zone }, did_not_resolve: didNotResolve },
    });
    const events = [
      finish(1, "S1", "stack.resolve", played.id, "bf"),
      finish(2, "S2", "stack.counter", countered.id, "ex"),
      finish(3, "S3", "stack.counter", fizzle.id, "gy", true),
      finish(4, "S5", "stack.counter", fizzle.id, "gy"),
    ];
    fixture.setLocalZones({ gy: [fizzle], ex: [countered], life: 40, lib_n: 91, bf: [played] });
    fixture.showMotionEvents(events);
    await publishOnFreshFrames(page, () => fixture.publish(priority("landed"), "active", [old[0]], [played]));
    await expect(field.getByTestId("zone-A-graveyard")).toHaveAccessibleName("Graveyard 1");
    await expect(field.getByTestId("zone-A-exile")).toHaveAccessibleName("Exile 1");
    await expect(field.locator("[data-card-ref='played']")).toBeVisible();
    const sample = () => page.evaluate(() => (window as Window & { stackArrivalSamples?: unknown[] }).stackArrivalSamples);
    const travel = reducedMotion === "no-preference";
    const shared = { travel: String(travel), moving: travel, ready: true, containsArt: false };
    await expect.poll(sample).toEqual([
      { stack: "S1", outcome: "resolve", ref: "played", zone: "bf", label: "Resolved", ...shared },
      { stack: "S2", outcome: "counter", ref: "countered", zone: "ex", label: "Countered", ...shared },
      { stack: "S3", outcome: "did-not-resolve", ref: "fizzle", zone: "gy", label: "Did not resolve", ...shared },
    ]);
    if (!travel) await expect(page.getByRole("status").filter({ hasText: "Stack updated." })).toBeAttached();
    await pass.press("Enter");
    await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["pass"]);
    fixture.showMotionEvents(events, false);
    await publishOnFreshFrames(page, () => fixture.publish(priority("full"), "active", [], [played]));
    await expect(page.locator("[data-stack-arrival]")).toHaveCount(0);
    expect(await sample()).toHaveLength(3);
    await info.attach("stack-arrivals", { contentType: "application/json", body: JSON.stringify(await sample()) });
  });
}

for (const reducedMotion of ["no-preference", "reduce"] as const) {
  test("@browser-rules @T15 presents verified public transfers with " + reducedMotion, async ({ page }, info) => {
    await page.clock.install();
    await page.emulateMedia({ reducedMotion });
    const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
    const field = page.getByTestId("meridian-field");
    const pass = page.getByTestId("action-pass");
    const priority = (id: string): Decision => ({
      id, kind: "priority", actor: "A", sim: 0, allow: ["pass"], cap: "cap:" + id, ctx: {},
      legal_actions: [{ id: "pass", action: "pass" }],
    });
    const relic = { id: "restored", n: "Relic", t: "Artifact" };
    const chief = { id: "returned", n: "Commander", t: "Legendary Creature" };
    const buried = { id: "buried", n: "Different Relic", t: "Artifact" };
    const hidden = { id: "concealed", n: "?", fd: 1 };
    fixture.setLocalZones({ life: 40, gy: [relic, chief, buried], cmd: [], ex: [hidden], lib_n: 91 });
    await fixture.publish(priority("loading"), "active", [], [], []);
    await expect(field.getByTestId("zone-A-graveyard")).toHaveAccessibleName("Graveyard 3");
    await expect(field).toHaveAttribute("data-field-renderer", "webgl");
    fixture.showMotionEvents([]);
    await fixture.publish(priority("source"), "active", [], [], []);
    await expect(pass).toBeEnabled();
    await page.evaluate(() => {
      type Sample = { from?: string; to?: string; ref?: string; travel?: string; moving: boolean; ready: boolean; art: boolean };
      const runtime = window as Window & { transferSamples?: Sample[] };
      runtime.transferSamples = [];
      new MutationObserver(records => {
        for (const change of records) for (const node of change.addedNodes) {
          if (!(node instanceof HTMLElement) || node.dataset.outcome !== "transfer") continue;
          const effect = node.getAnimations()[0]?.effect as KeyframeEffect | undefined;
          const frames = effect?.getKeyframes() ?? [];
          runtime.transferSamples?.push({
            from: node.dataset.outcomeFrom, to: node.dataset.outcomeTo, ref: node.dataset.outcomeRef,
            travel: node.dataset.outcomeTravel, art: Boolean(node.querySelector("img")),
            moving: frames[0]?.transform !== frames.at(-1)?.transform,
            ready: document.querySelector<HTMLButtonElement>("[data-testid='action-pass']")?.disabled === false,
          });
        }
      }).observe(document.body, { childList: true, subtree: true });
    });
    const move = (id: number, ref: string, from: string, to: string, seat: string, c = "zone.move") => ({
      id, a: "A", c, s: "", pub: true,
      motion: { v: 1, kind: "transfer", ref, from: { seat: "A", zone: from }, to: { seat, zone: to } },
    });
    const events = [move(1, relic.id, "gy", "bf", "B"), move(2, chief.id, "gy", "cmd", "A", "state.commander_zone"),
      move(3, hidden.id, "ex", "bf", "B")];
    fixture.setLocalZones({ life: 40, gy: [buried], cmd: [chief], ex: [], lib_n: 91 });
    fixture.showMotionEvents(events);
    await publishOnFreshFrames(page, () =>
      fixture.publish(priority("committed"), "active", [], [], [relic, { ...hidden, n: "Visible Now", fd: 0 }]));
    await expect(field.getByTestId("zone-A-command")).toHaveAccessibleName("Command 1");
    await expect(field.locator('[data-scene-key="restored"]')).toBeVisible();
    const samples = () => page.evaluate(() => (window as Window & { transferSamples?: unknown[] }).transferSamples);
    const travel = reducedMotion === "no-preference";
    await expect.poll(samples).toEqual([
      { from: "gy", to: "bf", ref: "restored", travel: String(travel), moving: travel, ready: true, art: false },
      { from: "gy", to: "cmd", ref: "returned", travel: String(travel), moving: travel, ready: true, art: false },
    ]);
    if (!travel) await expect(field.getByRole("status").filter({ hasText: "Card moved to the command zone." })).toBeAttached();
    await pass.press("Enter");
    await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["pass"]);
    fixture.showMotionEvents(events, false);
    await fixture.publish(priority("full-recovery"), "active", [], [], [relic]);
    await expect(field.locator('[data-outcome="transfer"]')).toHaveCount(0);
    expect(await samples()).toHaveLength(2);
    await info.attach("public-transfers", { contentType: "application/json", body: JSON.stringify(await samples()) });
  });
}

test("@browser-rules @T15 public library flights and Battle entry use the live table", async ({ page }, info) => {
  await page.clock.install();
  await page.setViewportSize({ width: 1440, height: 900 });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const field = page.getByTestId("meridian-field");
  const cards = [1, 2, 3, 4].map(i => ({ id: "A" + i, n: "Relic " + i, t: "Artifact" }));
  const battle = { id: "A7", n: "Invasion of Zendikar", t: "Battle — Siege", cid: "4b1874af", ctr: { defense: 3 }, protect: "B" };
  await page.route("**/api/v1/cards/*/image?**", route => route.fulfill({ contentType: "image/svg+xml",
    body: '<svg xmlns="http://www.w3.org/2000/svg" width="976" height="1362"><rect width="976" height="1362" fill="#295549"/></svg>' }));
  fixture.setLocalZones({ lib_n: 80, ex: [], gy: [] });
  await fixture.publish(null, "active", [{ ...battle, id: "S1", kind: "spell", ctl: "A" }]);
  await expect(field).toHaveAttribute("data-field-renderer", "webgl");
  await expect(field.locator("canvas[data-environment]")).toBeVisible();
  await field.evaluate(root => {
    const log = new Set<string>();
    new MutationObserver(() => {
      const sleeves = [...root.querySelectorAll<HTMLImageElement>('[data-draw-sleeve="B"]')];
      if (sleeves.length && sleeves.every(img => img.getAnimations().length && !img.dataset.cardRef && !img.dataset.drawFace && !img.alt)) {
        log.add("lib/hand/true/" + sleeves.length + "/false");
      }
      for (const node of root.querySelectorAll<HTMLElement>("[data-outcome-travel], [data-arrival-ref], [data-physical-drop]")) {
        const d = node.dataset;
        if (d.physicalDrop) log.add(d.physicalDrop + "/mesh");
        else if (d.arrivalRef) log.add([d.arrivalRef, d.arrivalMode].join("/"));
        else log.add([d.outcomeFrom, d.outcomeTo, d.outcomeTravel, node.getAnimations({ subtree: true }).length,
          node.hasAttribute("data-outcome-ref")].join("/"));
      }
      root.setAttribute("data-observed-flights", JSON.stringify([...log]));
    }).observe(root, { childList: true, subtree: true, attributes: true, attributeFilter: ["data-physical-drop"] });
  });
  fixture.showMotionEvents([{ id: 1, pub: true, c: "stack.resolve", a: "A", s: "Battle entered.",
    motion: { v: 1, kind: "stack", ref: "S1", arrival: { ref: battle.id, zone: "bf", seat: "A" } },
    entry_cues: { v: 1, cards: [{ ref: battle.id, seat: "A" }] } }]);
  await publishOnFreshFrames(page, () => fixture.publish(null, "active", [], [battle]));
  await expect(field).toHaveAttribute("data-observed-flights", /A7\/scene/);
  await expect(field).toHaveAttribute("data-observed-flights", /A7\/mesh/);
  await expect(field.locator('[data-seat="B"] [data-scene-key="A7"]')).toBeVisible();
  fixture.setLocalZones({ lib_n: 76, ex: cards, gy: [] });
  fixture.showMotionEvents(cards.map((_, i) => ({ id: i + 2, pub: true, c: "zone.move", s: "Exiled.",
    motion: { v: 1, kind: "pile_move", seat: "A", from: "lib", to: "ex" } })));
  await publishOnFreshFrames(page, () => fixture.publish(null, "active", [], [battle]));
  await expect(field).toHaveAttribute("data-observed-flights", /lib\/ex\/true\/4\/false/);
  await expect(field.locator("[data-outcome=pile]")).toHaveCount(0);
  fixture.setLocalZones({ lib_n: 73, ex: cards, gy: cards.slice(0, 3).map(c => ({ ...c, id: c.id + "0" })) });
  fixture.showMotionEvents([{ id: 6, pub: true, c: "card.mill", s: "Milled.",
    motion: { v: 1, kind: "mill", seat: "A", count: 3 } }]);
  await publishOnFreshFrames(page, () => fixture.publish(null, "active", [], [battle]));
  await expect(field).toHaveAttribute("data-observed-flights", /lib\/gy\/true\/3\/false/);
  const opponent = { lib_n: 70, hand_n: 2, gy: [] };
  await fixture.publish(null, "active", [], [battle], [], [], opponent);
  fixture.showMotionEvents([{ id: 7, pub: true, a: "B", c: "card.draw", s: "Drew.",
    motion: { v: 1, kind: "draw", count: 2 } }]);
  await publishOnFreshFrames(page, () => fixture.publish(null, "active", [], [battle], [], [], { ...opponent, lib_n: 68, hand_n: 4 }));
  await expect(field).toHaveAttribute("data-observed-flights", /lib\/hand\/true\/2\/false/);
  await info.attach("library-flights", { contentType: "application/json", body: (await field.getAttribute("data-observed-flights"))! });
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-rules @T15 graveyard exiles keep both wells and land one card at a time", async ({ page }) => {
  await page.clock.install();
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const field = page.getByTestId("meridian-field");
  const cards = (seat: string) => [1,2,3].map(n => ({ id: seat + n, n: "Relic " + n, t: "Artifact" }));
  const prior = [{ id: "B9", n: "Previously exiled", t: "Artifact" }];
  const event = (id: number, seat: string) => ({ id, c: "effect.public_zone_move_set", pub: true, a: "A",
    motion: { v: 1, kind: "transfer_set", from: "gy", to: "ex", cards: cards(seat).map(c => ({seat, ref:c.id})) } });
  const publish = (moved: boolean) => {
    fixture.setLocalZones({ gy: moved ? [] : cards("A"), ex: moved ? cards("A") : [], lib_n: 80 });
    return fixture.publish(null, "active", [], [], [], [], { lib_n: 81, gy: moved ? [] : cards("B"),
      ex: moved ? [...prior, ...cards("B")] : prior });
  };
  await publish(false);
  await expect(field.getByTestId("zone-B-exile")).toHaveAccessibleName("Exile 1");
  await expect(field.locator("canvas[data-environment]")).toBeVisible();
  await field.evaluate(root => {
    const log: Record<string,string[]> = { A: [], B: [] };
    (window as Window & { exileLog?: typeof log }).exileLog = log;
    new MutationObserver(() => {
      for (const node of root.querySelectorAll<HTMLElement>("[data-exile-series]")) {
        const entries = log[node.dataset.exileSeries!];
        const moving = node.querySelectorAll<HTMLElement>("[data-outcome=transfer]");
        const count = node.querySelector<HTMLElement>("[data-pile-label=Exile]")?.dataset.pileCount;
        const value = [moving.length,moving[0]?.dataset.outcomeRef,count].join("/");
        if (entries.at(-1) === value) continue;
        entries.push(value);
        // Playwright controls requestAnimationFrame, but the flight uses the
        // document timeline. Hold each iteration until the real frame callback
        // updates both wells, then let the last flight finish normally.
        const flight = moving[0].getAnimations()[0];
        const timing = flight.effect!.getTiming();
        if (entries.length === 1) flight.pause();
        if (entries.length < timing.iterations!) {
          flight.currentTime = Number(timing.duration) * entries.length;
        } else {
          flight.play();
        }
      }
    }).observe(root,{ childList:true, subtree:true, attributes:true, attributeFilter:["data-outcome-ref"] });
  });
  fixture.showMotionEvents([event(1,"A"),event(2,"B")]);
  await publishOnFreshFrames(page, () => publish(true));
  const log = () => page.evaluate(() => (window as Window & { exileLog?: Record<string,string[]> }).exileLog);
  const expected = { A:["1/A3/0","1/A2/1","1/A1/2"], B:["1/B3/1","1/B2/2","1/B1/3"] };
  await expect.poll(log).toEqual(expected);
  await expect(field.locator("[data-exile-series]")).toHaveCount(0);
  await expect(field.getByTestId("zone-B-exile")).toHaveAccessibleName("Exile 4");
  await expect(field.getByTestId("zone-A-exile")).toHaveAccessibleName("Exile 3");
  await page.emulateMedia({ reducedMotion: "reduce" });
  await publish(false);
  fixture.showMotionEvents([event(3,"A"),event(4,"B")]);
  await publish(true);
  await expect(field.locator("[data-exile-series]")).toHaveCount(0);
  expect(await log()).toEqual(expected);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-rules @T15 opponent damage and life loss use distinct 3D and contact cues in a duel", async ({ page }) => {
  await page.clock.install();
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const publish = (life: number) => fixture.publish(null, "active", [], [], undefined, [], { life, lib_n: 90, gy: [] });
  await publish(40);
  const field = page.getByTestId("meridian-field");
  const canvas = field.locator("canvas[data-environment]");
  await expect(canvas).toBeVisible();
  await canvas.evaluate(node => {
    const log: string[] = [];
    node.addEventListener("meridian-effect-contact", e => log.push((e as CustomEvent).detail.seat));
    node.addEventListener("meridian-resolution-marker", e => {
      const { key, phase } = (e as CustomEvent).detail;
      if (phase === "impact" && key.includes("-opponents-")) log.push(node.getAttribute("data-opponent-effect") ?? "");
    });
    (window as Window & { opponentLog?: string[] }).opponentLog = log;
  });
  const log = () => page.evaluate(() => (window as Window & { opponentLog?: string[] }).opponentLog);
  fixture.showMotionEvents([{ id: 1, a: "A", c: "effect.damage", pub: true, motion: {
    v: 1, kind: "effect_damage", each_opponent: true, hits: [{ recipient: { kind: "seat", ref: "B" }, amount: 1 }],
  } }]);
  // Drive impact frames without letting real GPU time run out the cue's deadline.
  const playToImpact = async (life: number, expected: string[]) => {
    await page.clock.pauseAt(await page.evaluate(() => Date.now() + 5_000));
    try {
      await publish(life);
      for (let frame = 0; frame < 95 && (await log())!.length < expected.length; frame++) {
        await page.clock.fastForward(50);
      }
      expect(await log()).toEqual(expected);
    } finally {
      await page.clock.resume();
    }
  };
  await playToImpact(39, ["pulse", "B"]);
  fixture.setLocalZones({ life: 44 });
  fixture.showMotionEvents([{ id: 2, a: "A", c: "effect.life", pub: true,
    motion: { v: 1, kind: "opponent_loss", losses: { B: 4 } } }]);
  await playToImpact(35, ["pulse", "B", "drain"]);
  await expect.poll(log).toEqual(["pulse", "B", "drain"]);
  await expect(canvas).not.toHaveAttribute("data-opponent-effect");
  expect(await log()).toEqual(["pulse", "B", "drain"]);
  expect(fixture.commands).toHaveLength(0);
});

for (const reducedMotion of ["no-preference", "reduce"] as const) {
  test("@browser-rules @T15 shows static effect damage with " + reducedMotion, async ({ page }, info) => {
    await page.emulateMedia({ reducedMotion });
    const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
    const priority = (id: string): Decision => ({
      id, kind: "priority", actor: "A", sim: 0, allow: ["pass"], cap: "cap:" + id, ctx: {},
      legal_actions: [{ id: "pass", action: "pass" }],
    });
    const field = page.getByTestId("meridian-field");
    const pass = page.getByTestId("action-pass");
    const relic = { id: "reference-relic", n: "Board Relic", t: "Artifact" };
    fixture.setLocalZones({ life: 40, bf: [relic] });
    await fixture.publish(priority("loading-effect"), "active");
    await expect(field.locator("[data-scene-key='reference-relic']")).toBeVisible();
    await expect(field).toHaveAttribute("data-field-renderer", /webgl|dom/);
    fixture.showMotionEvents([]);
    await fixture.publish(priority("before-effect"), "active");
    await expect(pass).toBeEnabled();
    await page.evaluate(() => {
      const runtime = window as Window & { effectSamples?: Array<{ text: string | null; still: boolean; ready: boolean }> };
      runtime.effectSamples = [];
      new MutationObserver(records => {
        for (const record of records) for (const node of record.addedNodes) {
          if (!(node instanceof HTMLElement) || !node.dataset.outcomeDamage) continue;
          const effect = node.getAnimations()[0]?.effect as KeyframeEffect | undefined;
          runtime.effectSamples?.push({
            text: node.textContent, still: effect?.getKeyframes().every(frame => frame.transform === undefined) === true,
            ready: document.querySelector<HTMLButtonElement>("[data-testid='action-pass']")?.disabled === false,
          });
        }
      }).observe(document.body, { childList: true, subtree: true });
    });
    const event = (id: number, code: string, amount: number) => ({
      id, a: "B", c: code, s: "", pub: true,
      motion: { v: 1, kind: "effect_damage", hits: [{ amount, recipient: { kind: "seat", ref: "A" } }] },
    });
    const events = [event(1, "effect.damage.prevented", 9), event(2, "effect.damage", 3)];
    fixture.showMotionEvents(events);
    await fixture.publish(priority("after-effect"), "active");
    await expect(field.locator("[data-player-ref='A'] strong")).toHaveText("40");
    const samples = () => page.evaluate(() => (window as Window & { effectSamples?: unknown[] }).effectSamples);
    await expect.poll(samples).toEqual([{ text: "3 damage", still: true, ready: true }]);
    await expect(field.locator("[data-combat-cue], [data-contact-stage]")).toHaveCount(0);
    if (reducedMotion === "reduce") {
      const status = field.getByRole("status").filter({ hasText: "3 damage" });
      await expect(status).toBeAttached();
      const priorWidth = await field.evaluate(el => el.clientWidth);
      await page.setViewportSize({ width: priorWidth + 480, height: 850 });
      await expect.poll(() => field.evaluate(el => el.clientWidth)).not.toBe(priorWidth);
      await page.emulateMedia({ forcedColors: "active", reducedMotion: "reduce" });
      await expect(field).toHaveAttribute("data-field-renderer", "dom");
      await expect(status).toBeAttached();
      await page.emulateMedia({ forcedColors: "none", reducedMotion: "no-preference" });
      await expect(status).toHaveCount(0);
    }
    await pass.press("Enter");
    await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["pass"]);
    await expect(field.locator("[data-outcome-damage]")).toHaveCount(0);
    await info.attach("effect-damage", { contentType: "application/json", body: JSON.stringify(await samples()) });
  });
}

test("@browser-rules @T15 settles an owner draw in the moving fan when a commander becomes castable", async ({ page }) => {
  await page.clock.install();
  await page.setViewportSize({ width: 1600, height: 900 });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const commander = { id: "A1", n: "Captain", cmd: true, t: "Legendary Creature" };
  const plains = { id: "A30", n: "Plains", t: "Basic Land — Plains" };
  const angel = { id: "A121", n: "Serra Angel", t: "Creature" };
  const drawn = { ...plains, id: "A19" };
  const decision = (id: string): Decision => ({
    id, kind: "priority", actor: "A", sim: 0, allow: ["cast", "pass"], cap: "cap:" + id, ctx: {},
    legal_actions: [{ id: "pass", action: "pass" },
      { id: "cast-captain", action: "cast", card: commander.id, from: "command", label: "Cast Captain" }],
  });
  fixture.setLocalZones({ hand_n: 2, lib_n: 28, cmd: [commander] });
  await fixture.publish(null, "active", [], [], [], [plains, angel]);
  const hand = page.getByTestId("tabletop-hand");
  await expect(page.getByTestId("meridian-field")).toHaveAttribute("data-field-renderer", "webgl");
  const old = hand.locator('[data-fan-face="A30"]');
  await expect(old).toBeVisible();
  await old.evaluate(node => Promise.all(node.parentElement!.getAnimations().map(a => a.finished)));
  const start = (await old.boundingBox())!.x;
  await page.evaluate(() => {
    new MutationObserver((_, observer) => {
      const travel = document.querySelector("[data-draw-face]");
      if (!travel) return;
      observer.disconnect();
      for (const element of document.querySelectorAll('[data-zone-cue="draw"],[data-draw-face]')) {
        for (const animation of element.getAnimations()) {
          animation.pause();
          animation.currentTime = Number(animation.effect!.getTiming().duration) * .45;
        }
      }
    }).observe(document.body, { childList: true, subtree: true });
  });
  fixture.setLocalZones({ hand_n: 3, lib_n: 27, cmd: [commander] });
  fixture.showMotionEvents([{ id: 51, c: "card.draw", a: "A", pub: true,
    motion: { v: 1, kind: "draw", count: 1, ref: drawn.id } }]);
  await publishOnFreshFrames(page, () => fixture.publish(decision("one"), "active", [], [], [], [plains, angel, drawn]));
  await expect(hand.locator("[data-zone-offer=cmd]")).toBeVisible();
  await expect(page.locator("[data-draw-face]")).toHaveCount(1);
  const face = hand.locator('[data-fan-face="A19"]');
  await expect(face).toHaveAttribute("data-dealing", "true");
  fixture.showMotionEvents([]);
  await fixture.publish(decision("two"), "active", [], [], [], [plains, angel, drawn]);
  await expect(face).toHaveAttribute("data-dealing", "true");
  await old.evaluate(node => Promise.all(node.parentElement!.getAnimations().map(a => a.finished)));
  const end = (await old.boundingBox())!.x;
  expect(Math.abs(end - start)).toBeLessThan(100);
  const error = await face.evaluate(node => {
    const travelling = document.querySelector("[data-draw-face]")!;
    for (const element of document.querySelectorAll('[data-zone-cue="draw"],[data-draw-face]')) {
      for (const animation of element.getAnimations()) animation.finish();
    }
    const to = node.getBoundingClientRect(), from = travelling.getBoundingClientRect();
    return Math.max(Math.abs(to.x - from.x), Math.abs(to.y - from.y),
      Math.abs(to.width - from.width), Math.abs(to.height - from.height));
  });
  expect(error).toBeLessThan(1);
  await expect(face).not.toHaveAttribute("data-dealing");
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-rules @T15 deals the exact local draw and moves a played exile land without consuming the hand", async ({ page }, info) => {
  await page.clock.install();
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const spare = { id: "A11", n: "Swamp", t: "Basic Land — Swamp" };
  const drawn = { id: "A12", n: "Forest", t: "Basic Land — Forest" };
  const land = { id: "A13", cid: "f5f5f513", n: "Mountain", t: "Basic Land — Mountain" };
  const exiled = { ex_n: 1, ex: [land] };
  const priority = (id: string, offered: boolean): Decision => ({
    id, kind: "priority", actor: "A", sim: 0, allow: ["play_land", "pass"], cap: "cap:" + id, ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }, ...(offered ? [{
      id: "land-from-exile", action: "play_land", card: land.id, from: "exile", label: "Play Mountain",
    }] : [])],
  });
  const portrait = Buffer.from("UklGRjQAAABXRUJQVlA4ICgAAABwAQCdASoBAAEAAUAmJaACdAGIQAD+9j/YMttoff/JT/7yv9d2zAAA", "base64");
  await page.route("**/api/v1/cards/f5f5f513/image?**", route =>
    route.fulfill({ contentType: "image/webp", body: portrait }));
  const opponent = { lib_n: 95, hand_n: 1, gy: [] };
  fixture.setLocalZones({ lib_n: 95, hand_n: 1, ...exiled });
  await fixture.publish(priority("loaded", true), "active", [], [], [], [spare], opponent);
  const field = page.getByTestId("meridian-field");
  const hand = page.getByTestId("tabletop-hand");
  await expect(hand.locator('[data-fan-entry="A11"]')).toBeVisible();
  await expect(field.locator("canvas")).toBeVisible();
  await page.evaluate(() => {
    type Sample = { kind: string; count?: string; origin?: string; ref?: string; hidden: string[]; back: boolean; decisionReady: boolean };
    const samples: Sample[] = [];
    (window as Window & { zoneSamples?: Sample[] }).zoneSamples = samples;
    new MutationObserver(records => {
      for (const change of records) for (const node of change.addedNodes) {
        if (!(node instanceof HTMLImageElement) || !node.dataset.zoneCue) continue;
        const pass = document.querySelector<HTMLButtonElement>('[data-testid="action-pass"]');
        samples.push({
          kind: node.dataset.zoneCue, ref: node.dataset.zoneCueRef, origin: node.dataset.zoneCueOrigin,
          count: node.dataset.zoneCueCount, back: node.src.startsWith("data:image/png"),
          hidden: [...document.querySelectorAll<HTMLElement>("[data-dealing][data-fan-face]")]
            .map(face => face.dataset.fanFace!).sort(),
          decisionReady: pass?.disabled === false,
        });
      }
    }).observe(document.body, { childList: true, subtree: true });
  });
  const samples = () => page.evaluate(() => (window as Window & { zoneSamples?: Record<string, unknown>[] }).zoneSamples ?? []);
  fixture.setLocalZones({ lib_n: 94, hand_n: 2, ...exiled });
  fixture.showMotionEvents([
    { id: 1, c: "card.draw", a: "A", s: "draw", pub: true, motion: { v: 1, kind: "draw", count: 1, ref: drawn.id } },
    { id: 2, c: "card.draw", a: "B", s: "draw", pub: true, motion: { v: 1, kind: "draw", count: 1 } },
  ]);
  await publishOnFreshFrames(page, () => fixture.publish(priority("drawn", true), "active", [], [], [], [spare, drawn], { ...opponent, lib_n: 94, hand_n: 2 }));
  await expect.poll(samples).toEqual([{ kind: "draw", ref: undefined, origin: undefined, count: "1", back: true,
    hidden: ["A12"], decisionReady: true }]);
  await expect(hand.locator('[data-fan-face="A12"]')).not.toHaveAttribute("data-dealing");
  await expect(field.locator('[data-player-ref="B"] [data-opponent-hand="2"]')).toHaveAttribute("aria-label", "2 cards in hand");

  const offer = hand.locator('[data-zone-offer="ex"][data-card-ref="A13"]');
  // The request is logged before the response is delivered. Finish the
  // receipt before publishing the next decision and measuring its controls.
  const accepted = page.waitForResponse(r => r.url().endsWith("/commands") && r.request().method() === "POST");
  await offer.click();
  await (await accepted).finished();
  await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["land-from-exile"]);
  expect(await samples()).toHaveLength(1);
  fixture.setLocalZones({ lib_n: 94, hand_n: 2, ex_n: 0, ex: [] });
  fixture.showMotionEvents([{ id: 3, c: "land.play", a: "A", s: "land", pub: true,
    motion: { v: 1, kind: "land", ref: land.id } }]);
  await publishOnFreshFrames(page, () => fixture.publish(priority("landed", false), "active", [], [{ ...land, tap: 1 }], [], [spare, drawn],
    { ...opponent, lib_n: 94, hand_n: 2 }));
  await expect.poll(async () => (await samples()).slice(1)).toEqual([{
    kind: "land", ref: "A13", origin: "ex", count: undefined, back: false, hidden: [], decisionReady: true,
  }]);
  await expect(hand).toHaveAttribute("data-hand-count", "2");
  await expect(field.locator('[data-scene-key="A13"]')).toHaveAttribute("data-tapped", "true");
  expect(fixture.commands).toHaveLength(1);
  await info.attach("zone-motion", { contentType: "application/json", body: JSON.stringify(await samples()) });
});

test("@browser-rules @T15 animates stack events by exact ref and keeps the priority action live", async ({ page }, info) => {
  await page.clock.install();
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const permanent = { id: "source-1", n: "Furnace", t: "Artifact" };
  const item = (id: string, kind = "spell") => ({ id, kind, ctl: "A", n: "Identical", t: "Artifact" });
  const event = (id: number, c: string, ref: string, pub = true) =>
    ({ id, a: "A", c, s: "unparsed summary", pub, motion: { v: 1, kind: "stack", ref } });
  const priority = (id: string): Decision => ({
    id, kind: "priority", actor: "A", sim: 0, allow: ["pass"], cap: "cap:" + id, ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }],
  });
  await fixture.publish(priority("empty"), "active", [], [permanent], []);
  await expect(page.getByTestId("meridian-field").locator("canvas")).toBeVisible();
  await page.evaluate(() => {
    const cues: Array<{ ref: string; kind: string; origin?: string; actionReady: boolean; outcome: string }> = [];
    (window as Window & { stackCues?: typeof cues }).stackCues = cues;
    const still: number[] = [];
    (window as Window & { stillCues?: number[] }).stillCues = still;
    new MutationObserver(records => {
      for (const record of records) for (const node of record.addedNodes) {
        if (!(node instanceof HTMLElement) || !node.dataset.stackCue) continue;
        if (matchMedia("(prefers-reduced-motion: reduce)").matches)
          still.push(node.getAnimations({ subtree: true }).length);
        const pass = document.querySelector<HTMLButtonElement>('[data-meridian-action-cluster] [data-testid="action-pass"]');
        cues.push({ ref: node.dataset.stackCueRef!, kind: node.dataset.stackCue,
          origin: node.dataset.stackCueOrigin, actionReady: pass?.disabled === false, outcome: node.textContent ?? "" });
      }
    }).observe(document.body, { childList: true, subtree: true });
  });
  const cues = () => page.evaluate(() => (window as Window & { stackCues?: unknown[] }).stackCues ?? []);
  const spell = item("S1");
  const ability = { ...item("S2", "activated_ability"), trace: { source: { ref: permanent.id } } };
  const unproved = item("S3");
  fixture.showMotionEvents([event(1, "stack.cast", "S1"), event(2, "stack.activate", "S2")]);
  await publishOnFreshFrames(page, () =>
    fixture.publish(priority("response"), "active", [ability, spell, unproved], [permanent], []));
  const stack = page.getByTestId("stack-panel");
  await expect(stack.locator("[data-stack-ref]")).toHaveCount(3);
  await expect.poll(cues).toEqual([
    { ref: "S1", kind: "enter", origin: undefined, actionReady: true, outcome: "" },
    { ref: "S2", kind: "enter", origin: "source-1", actionReady: true, outcome: "" },
  ]);
  const passing = page.waitForResponse(response =>
    response.request().method() === "POST" && response.url().endsWith("/commands"));
  await page.getByTestId("action-pass").press("Enter");
  expect(await (await passing).finished()).toBeNull();
  await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["pass"]);
  const sacrificed = { ...item("S4", "triggered_ability"), trace: { source: { ref: permanent.id } } };
  fixture.showMotionEvents([
    event(3, "stack.counter", "S2"), event(4, "stack.resolve", "S1"),
    event(5, "stack.trigger", "S4"), event(6, "stack.cast", "S5"), event(7, "stack.resolve", "S5"),
  ]);
  await publishOnFreshFrames(page, () => fixture.publish(priority("settled"), "active", [sacrificed, unproved], [], []));
  await expect(stack.locator("[data-stack-ref]")).toHaveCount(2);
  await expect.poll(async () => (await cues()).slice(2)).toEqual([
    { ref: "S2", kind: "counter", origin: undefined, actionReady: true, outcome: "Countered" },
    { ref: "S1", kind: "resolve", origin: undefined, actionReady: true, outcome: "Resolved" },
    { ref: "S4", kind: "enter", origin: undefined, actionReady: true, outcome: "" },
  ]);
  await expect(stack.locator('[data-stack-ref="S4"]')).toBeVisible();

  await page.emulateMedia({ reducedMotion: "reduce" });
  fixture.showMotionEvents([], false);
  await fixture.publish(priority("baseline"), "active", [sacrificed, unproved], [], []);
  fixture.showMotionEvents([event(8, "stack.resolve", "S4"), event(9, "stack.counter", "S3", false)]);
  await publishOnFreshFrames(page, () => fixture.publish(priority("reduced"), "active", [], [], []));
  await expect(stack).toHaveCount(0);
  await expect(page.getByText("Stack item resolved.", { exact: true })).toHaveCount(1);
  await expect.poll(() => page.evaluate(() => (window as Window & { stillCues?: number[] }).stillCues)).toEqual([0]);
  await expect.poll(async () => (await cues()).slice(5)).toEqual([
    { ref: "S4", kind: "resolve", origin: undefined, actionReady: true, outcome: "Resolved" },
  ]);
  expect(fixture.commands.map(command => command.action_id)).toEqual(["pass"]);
  await info.attach("stack-motion-witness", { contentType: "application/json", body: JSON.stringify(await cues()) });
});

test("@browser-rules @T15 plays stack outcomes only for rows visible in the scrolled rail", async ({ page }) => {
  await page.clock.install();
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const rows = Array.from({ length: 60 }, (_, index) => ({
    id: "S" + (index + 1), ctl: "A", kind: "spell", n: "Fixture spell " + (index + 1),
  }));
  await fixture.publish(null, "active", rows, [], []);
  const list = page.getByTestId("stack-panel").getByRole("list", { name: "Next to resolve first" });
  await expect(list).toBeVisible();
  await list.evaluate(element => {
    const recorded: string[] = [];
    (window as Window & { removedStackCues?: string[] }).removedStackCues = recorded;
    new MutationObserver(records => {
      for (const change of records) for (const node of change.addedNodes) {
        if (node instanceof HTMLElement && node.dataset.stackCueRef) recorded.push(node.dataset.stackCueRef);
      }
    }).observe(document.body, { childList: true, subtree: true });
    element.scrollTop = element.scrollHeight - element.clientHeight - 40;
  });
  const visible = () => list.evaluate(element => {
    const clip = element.getBoundingClientRect();
    const inside = (id: string) => {
      const box = element.querySelector('[data-stack-ref="' + id + '"]')!.getBoundingClientRect();
      return box.bottom > clip.top && box.top < clip.bottom;
    };
    return { hidden: inside("S5"), shown: inside("S57") };
  });
  await expect.poll(visible).toEqual({ hidden: false, shown: true });
  // Let the scroll handler replace its geometry snapshot before this accepted delta.
  await list.evaluate(() => new Promise<void>(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve()))));
  fixture.showMotionEvents(["S5", "S57"].map((ref, index) => ({
    id: index + 1, a: "A", c: "stack.resolve", s: "revealed public result", pub: true,
    motion: { v: 1, kind: "stack", ref },
  })));
  await publishOnFreshFrames(page, () => fixture.publish(null, "active", rows.filter(row => row.id !== "S5" && row.id !== "S57"), [], []));
  await expect.poll(() => page.evaluate(() => (window as Window & { removedStackCues?: string[] }).removedStackCues)).toEqual(["S57"]);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-rules @T15 turns acknowledged taps while the next decision is usable", async ({ page }, info) => {
  test.slow();
  await page.clock.install();
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false, autoMana: false }, "A", "/tabletop");
  const forest = { id: "forest-1", cid: "f5f5f501", n: "Forest", t: "Basic Land — Forest" };
  const copy = { ...forest, id: "forest-2" };
  const offer = { id: "green", action: "activate", source: forest.id, from: "battlefield", mana_ability: true,
    label: "Add green mana", cost_summary: { tap: 1 } };
  const nextPriority = (id: string, actions = false): Decision => ({
    id, kind: "priority", actor: "A", sim: 0, allow: ["activate", "pass"], cap: "cap:" + id, ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }, ...(actions ? [offer] : [])],
  });
  fixture.setDefinitions([{ ...forest, produced_mana: ["G"] }]);
  const webp = Buffer.from("UklGRjQAAABXRUJQVlA4ICgAAABwAQCdASoBAAEAAUAmJaACdAGIQAD+9j/YMttoff/JT/7yv9d2zAAA", "base64");
  await page.route("**/api/v1/cards/f5f5f501/image?**", route =>
    route.fulfill({ contentType: "image/webp", body: webp }));
  await fixture.publish(nextPriority("original", true), "active", [], [forest, copy], []);
  const field = page.getByTestId("meridian-field");
  const canvas = field.locator("canvas");
  await expect(canvas).toHaveAttribute("data-texture-ready", "1");
  await page.evaluate(() => {
    const samples: Array<{ pose: string; decisionReady: boolean }> = [];
    (window as Window & { tapSamples?: typeof samples }).tapSamples = samples;
    new MutationObserver(records => {
      for (const entry of records) {
        if (!(entry.target instanceof HTMLCanvasElement)) continue;
        const sample = entry.target.dataset.tapMotion;
        if (sample && sample !== samples.at(-1)?.pose) {
          const pass = document.querySelector<HTMLButtonElement>('[data-meridian-action-cluster] [data-testid="action-pass"]');
          samples.push({ pose: sample, decisionReady: pass?.disabled === false });
        }
      }
    }).observe(document, { attributes: true, attributeFilter: ["data-tap-motion"], subtree: true });
  });
  const samples = () => page.evaluate(() => (window as Window & {
    tapSamples?: Array<{ pose: string; decisionReady: boolean }>;
  }).tapSamples ?? []);
  const slot = field.locator('[data-card-ref="forest-1"]');
  const bounds = (await slot.boundingBox())!;
  await expect(field.locator('[data-card-ref="forest-2"]')).toBeVisible();
  await expect(slot).not.toHaveAttribute("data-outcome-grouped","true");
  await page.mouse.dblclick(bounds.x + bounds.width / 2, bounds.y + bounds.height / 2);
  await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["green"]);
  expect(await samples()).toEqual([]);

  fixture.showMotionEvents([]);
  await publishOnFreshFrames(page, () =>
    fixture.publish(nextPriority("resolved"), "active", [], [{ ...forest, tap: 1 }, copy], []));
  await expect(slot).toHaveAttribute("data-tapped", "true");
  await expect(field.getByRole("group", { name: "Tapped lands", exact: true })).toBeVisible();
  await expect(field.getByRole("group", { name: "Untapped lands", exact: true })).toBeVisible();
  await expect.poll(async () => (await samples()).length).toBe(1);
  const accepted = (await samples())[0];
  expect(accepted.decisionReady).toBe(true);
  const [tapped] = JSON.parse(accepted.pose) as Array<{ ref: string; from: { x: number; yaw: number }; to: { x: number; yaw: number } }>;
  expect(tapped.ref).toBe("forest-1");
  expect(tapped.from.yaw).toBe(0);
  expect(tapped.to.yaw).toBe(Math.PI / 2);
  expect(tapped.to.x).toBeGreaterThan(tapped.from.x);
  const pass = page.getByTestId("action-pass");
  await expect(pass).toBeEnabled();
  await pass.press("Enter");
  await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["green", "pass"]);

  fixture.showMotionEvents([]);
  await page.clock.runFor(600);
  await publishOnFreshFrames(page, () => fixture.publish(nextPriority("untapped"), "active", [], [forest, copy], []));
  await expect(slot).not.toHaveAttribute("data-tapped", "true");
  await expect.poll(async () => (await samples()).length).toBe(2);
  const [upright] = JSON.parse((await samples())[1].pose) as Array<typeof tapped>;
  expect(upright.from.yaw).toBe(Math.PI / 2);
  expect(upright.to.yaw).toBe(0);
  await page.clock.runFor(600);
  fixture.showMotionEvents([]);
  await publishOnFreshFrames(page, () => fixture.publish(nextPriority("double"), "active", [],
    [{ ...forest, tap: 1 }, { ...copy, tap: 1 }], []));
  await expect.poll(async () => (await samples()).length).toBe(3);
  const tracks = JSON.parse((await samples())[2].pose);
  expect(tracks.map((t: {ref:string})=>t.ref)).toEqual(["forest-1","forest-2"]);
  expect(tracks.map((t: {delay:number})=>t.delay)).toEqual([0,55]);
  await page.clock.runFor(600);
  fixture.showMotionEvents([]);
  await publishOnFreshFrames(page, () => fixture.publish(nextPriority("turn-upright"), "active", [], [forest], []));
  await expect(slot).not.toHaveAttribute("data-tapped", "true");
  await expect.poll(async () => (await samples()).length).toBe(4);

  await page.emulateMedia({ reducedMotion: "reduce" });
  fixture.showMotionEvents([]);
  await fixture.publish(nextPriority("reduced"), "active", [], [{ ...forest, tap: 1 }], []);
  await expect(slot).toHaveAttribute("data-tapped", "true");
  expect(await samples()).toHaveLength(4);
  expect(fixture.commands).toHaveLength(2);
  await info.attach("accepted-tap-and-untap", { contentType: "application/json", body: JSON.stringify(await samples()) });
});

test("@T35 a variable flying Shark keeps the same token art on the board and in the floating viewer", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const card = { id:"T1", cid:"custom-t", tok:1, n:"Shark Token", t:"Creature - Shark", p:1, q:1, k:["Flying"] };
  const key = "0ec3e537bd373fbb0d7963e7";
  fixture.setTokenArt({ T1: key });
  // No custom print was confirmed for this face. Use the publicly visible
  // token artwork even while the custom-art layer retries the request.
  await page.route("**/artwork/status", r => r.fulfill({json:{active:true,epoch:0,saved_version:"1",approved_seats:["D"]}}));
  await page.route("**/artwork/preload**", r => r.fulfill({json:{version:"1",faces:[]}}));
  await page.route("**/artwork/image?**", r => r.fulfill({json:{png:null}}));
  fixture.setAdditionalBoards({ D: { life: 40, in: 1, bf: [card], lib_n: 90, hand_n: 2 } });
  const seen: string[] = [];
  await page.route("**/api/v1/cards/token/image?**", route => {
    const query = new URL(route.request().url()).searchParams;
    seen.push(query.get("size") + "/" + query.get("token_art"));
    return route.fulfill({ contentType:"image/svg+xml", body:'<svg xmlns="http://www.w3.org/2000/svg" width="488" height="680"><rect width="488" height="680" fill="#155673"/></svg>' });
  });
  await fixture.publish(null, "active", [], [], []);
  const field = page.getByTestId("meridian-field");
  await expect(field.locator("canvas[data-texture-ready]")).toHaveAttribute("data-texture-ready", "1");
  expect(seen).toContain("png/" + key);
  await field.locator("[data-scene-key=T1]").focus();
  const art = page.getByTestId("hover-card-preview").locator(".inspector-art > img");
  await expect(art).toHaveAttribute("src", new RegExp("token_art=" + key));
  await expect.poll(() => art.evaluate(img => (img as HTMLImageElement).naturalWidth)).toBe(488);
});

test("@T35 searched tapped land waits for its exact owner print and lands once from the library", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass:false }, "A", "/tabletop");
  const card = { id: "A14", cid: "a0000014", n: "Island", t: "Basic Land", tap: 1 };
  const asset = "a".repeat(64);
  const webp = "UklGRjQAAABXRUJQVlA4ICgAAABwAQCdASoBAAEAAUAmJaACdAGIQAD+9j/YMttoff/JT/7yv9d2zAAA";
  let release!: () => void;
  const hold = new Promise<void>(resolve => { release = resolve; });
  const reads: string[] = [];
  await page.route("**/artwork/status", r => r.fulfill({json:{active:true,epoch:1,saved_version:"a",approved_seats:["A"]}}));
  await page.route("**/artwork/preload", r => r.fulfill({json:{version:"a", originals:[], faces:[
    {seat:"A",oracle:card.cid,face:0,asset,path:"/approved/land",preview_width:976},
  ]}}));
  await page.route("**/approved/land?**", async r => {
    await hold;
    await r.fulfill({json:{asset,webp,card:{name:card.n, artwork_kind:"full_card",mana_cost:"",oracle_text:"",type_line:card.t,colors:[]}}});
  });
  await page.route("**/artwork/image?**", r => {
    reads.push(new URL(r.request().url()).searchParams.get("reference")!);
    return r.fulfill({json:{missing:true,png:null}});
  });
  const loading = page.waitForRequest(r => r.url().includes("/approved/land?"));
  fixture.setLocalZones({ lib_n: 86, gy: [] });
  await fixture.publish(null);
  await loading;
  const field = page.getByTestId("meridian-field");
  await expect(field.locator("canvas[data-environment]")).toBeVisible();
  await field.evaluate(root => {
    const log: string[] = [];
    (window as Window & { searchLog?: string[] }).searchLog = log;
    root.addEventListener("meridian-touchdown", event => {
      const flight = root.querySelector<HTMLImageElement>("[data-library-arrival=A14]");
      log.push([(event as CustomEvent).detail, flight?.dataset.zoneCueOrigin, flight?.src.startsWith("data:image/webp")].join("/"));
    });
  });
  fixture.setLocalZones({ lib_n: 85, gy: [] });
  fixture.showMotionEvents([{id:2,a:"A",c:"library.search",pub:true,entry_cues:{v:1,cards:[{ref:card.id,seat:"A",from:"lib"}]}}]);
  await publishOnFreshFrames(page, () => fixture.publish(null,"active",[],[card]));
  try { await expect(field.locator("[data-landing-destination=A14]")).toHaveCount(1); }
  finally { release(); }
  const log = () => page.evaluate(() => (window as Window & { searchLog?: string[] }).searchLog);
  await expect.poll(log).toEqual(["A14/lib/true"]);
  await expect(field.locator("[data-landing-destination=A14]")).toHaveCount(0);
  await expect(field.locator("[data-scene-key=A14]")).toHaveAttribute("data-tapped", "true");
  expect(await log()).toHaveLength(1);
  expect(reads).not.toContain(card.id);
});

test("@T35 bounced cards travel to the owner's hand and only projected knowledge persists", async ({ page }) => {
  await page.addInitScript(id => localStorage.setItem("np:tabletop:v1:" + id, JSON.stringify({ scene: false })), guestId);
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const own = {id:"A12", n:"Swamp", cid:"a0000012", t:"Basic Land", owner:"A"};
  const other = {id:"B12", n:"Island", cid:"b0000012", t:"Basic Land", owner:"B"};
  const field = page.getByTestId("meridian-field");
  await fixture.publish(null,"active",[],[other],[own],[],{lib_n:80,hand_n:0,gy:[]});
  await expect(field.locator("[data-scene-key=B12]")).toBeVisible();
  await field.evaluate(root => {
    new MutationObserver(rows => {
      for (const row of rows) for (const node of row.addedNodes) {
        if (node instanceof HTMLElement && node.dataset.outcome === "return")
          root.setAttribute("data-return-" + node.dataset.outcomeRef, node.dataset.outcomeSeat!);
      }
    }).observe(root,{childList:true,subtree:true});
  });
  fixture.showMotionEvents([{id:2,c:"stack.resolve",pub:true,a:"A",return_cues:{v:1,cards:[{ref:own.id,seat:"A"},{ref:other.id,seat:"B"}]}}]);
  await fixture.publish(null,"active",[],[],[],[own],{lib_n:80,hand_n:1,gy:[],known_hand:[other]});
  await expect(field).toHaveAttribute("data-return-b12","B");
  await expect(field).toHaveAttribute("data-return-a12","A");
  await expect(field.locator("[data-outcome=return]")).toHaveCount(0);
  await expect(field.locator("[data-known-hand=B]")).toBeVisible();
  await expect(field.locator("[data-fan-face=A12]")).toBeVisible();
  fixture.showMotionEvents([]);
  await fixture.publish(null,"active",[],[],[],[own],{lib_n:80,hand_n:1,gy:[]});
  await expect(field.locator("[data-known-hand=B]")).toHaveCount(0);
  expect(fixture.commands).toHaveLength(0);
});

test("@T35 uses a decoded approved deck face immediately when Grenzo reveals a creature", async ({ page }) => {
  const fixture = await table(page, {autoPass:false}, "A", "/tabletop");
  const card = {id:"A26", n:"Ravenous Chupacabra", t:"Creature", cid:"7b459306", p:2, q:2, owner:"A"};
  const asset = "f".repeat(64);
  const webp = "UklGRjQAAABXRUJQVlA4ICgAAABwAQCdASoBAAEAAUAmJaACdAGIQAD+9j/YMttoff/JT/7yv9d2zAAA";
  const reads: string[] = [];
  await page.route("**/artwork/status", r => r.fulfill({json:{active:true,epoch:1,saved_version:"a",approved_seats:["A"]}}));
  await page.route("**/artwork/preload", r => r.fulfill({json:{version:"a", originals:[], faces:[
    {seat:"A",oracle:card.cid,face:0,asset,path:"/approved/creature",preview_width:976},
  ]}}));
  await page.route("**/approved/creature?**", r => r.fulfill({json:{asset,webp,card:{
    name:card.n, artwork_kind:"full_card",mana_cost:"",oracle_text:"",type_line:card.t,colors:[],
  }}}));
  await page.route("**/artwork/image?**", r => {
    reads.push(new URL(r.request().url()).searchParams.get("reference")!);
    return r.fulfill({json:{png:null}});
  });
  fixture.setLocalZones({ lib_n: 72, gy: [] });
  const preload = page.waitForResponse(r => r.url().includes("/approved/creature?"));
  await fixture.publish(null,"active",[],[],[]);
  await preload;
  await expect(page.getByTestId("meridian-field").locator("canvas").first()).toBeVisible();
  fixture.setLocalZones({ lib_n: 71, gy: [] });
  fixture.showMotionEvents([
    { id:1, pub:true, c:"zone.move", s:"Ravenous Chupacabra moved from the library to the graveyard.",
      motion:{v:1,kind:"library_graveyard",ref:card.id,seat:"A",to:"bf"} },
    { id:2, pub:true, c:"zone.move", s:"Ravenous Chupacabra moved from the graveyard to the battlefield." },
    { id:3, pub:true, c:"stack.resolve", a:"A", s:"Resolved Grenzo, Dungeon Warden: Put the bottom card into your graveyard.",
      entry_cues:{v:1,cards:[{ref:card.id,seat:"A"}]} },
  ]);
  await publishOnFreshFrames(page, () => fixture.publish(null,"active",[],[card],[]));
  await expect(page.locator('[data-outcome=bottom][data-outcome-to=bf]')).toHaveCSS("background-image", /data:image\/webp/);
  await expect(page.locator('[data-scene-key][data-card-ref="A26"]')).toHaveAttribute("data-saved-print","true");
  expect(reads).not.toContain(card.id);
});

test("@browser-lifecycle @T35 holds the first frame for a revealed print, including draws and remote public art", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const webp = "UklGRjQAAABXRUJQVlA4ICgAAABwAQCdASoBAAEAAUAmJaACdAGIQAD+9j/YMttoff/JT/7yv9d2zAAA";
  const card = { id: "A12", cid: "a0000012", n: "Island", t: "Basic Land — Island" };
  const other = { id: "B21", cid: "b0000021", n: "Sapphire", t: "Artifact" };
  const shared = { ...other, id: "B22", cid: "b0000022" };
  const payload = (item: typeof card) => ({ asset: item.cid.padStart(64, "0"), webp,
    card: { name: item.n, artwork_kind: "full_card", mana_cost: "", oracle_text: "", type_line: item.t, colors: [] } });
  let release!: () => void, confirm!: () => void;
  const downloading = new Promise<void>(resolve => { release = resolve; });
  const checking = new Promise<void>(resolve => { confirm = resolve; });
  const originalRequests: string[] = [], lookups: string[] = [];
  await page.route("**/api/v1/cards/*/image?**", route => {
    originalRequests.push(route.request().url());
    return route.abort();
  });
  await page.route("**/artwork/status", route => route.fulfill({
    json: { active: true, epoch: 1, saved_version: "one", public_version: "public", approved_seats: ["A"] },
  }));
  await page.route("**/artwork/preload", route => route.fulfill({ json: { version: "one", originals: [],
    faces: [{ seat: "A", oracle: card.cid, face: 0, asset: payload(card).asset, path: "/approved/one", preview_width: 976 }] } }));
  await page.route("**/approved/one?**", async route => {
    await downloading;
    await route.fulfill({ json: payload(card) });
  });
  await page.route("**/artwork/image?**", async route => {
    const params = new URL(route.request().url()).searchParams;
    const ref = params.get("reference");
    lookups.push(String(ref));
    if (ref === other.id) await checking;
    const data = payload(ref === other.id ? other : ref === shared.id ? shared : card);
    await route.fulfill({ json: params.get("known") === data.asset ? { asset: data.asset } : data });
  });
  const field = page.getByTestId("meridian-field");
  const library = field.locator("[data-zone-well='lib'][data-card-ref='A12']");
  fixture.setLocalZones({ lib_n: 9, hand_n: 0 });
  await fixture.publish(null);
  await expect(field.locator("canvas")).toBeVisible();
  fixture.setLocalZones({ lib_n: 9, hand_n: 0, known_top: [card], public_top: true });
  fixture.showMotionEvents([]);
  await fixture.publish(null, "active", [], [], [other]);
  await expect(field.locator("[data-library-visibility='Revealed']")).toBeVisible();
  await expect.poll(() => lookups).toContain(other.id);
  await expect(field.locator("[data-library-turn]")).toHaveCount(0);
  expect(originalRequests).toEqual([]);
  release();
  await expect(library).toHaveAttribute("data-saved-print", "true");
  await expect(field.locator("canvas")).toHaveAttribute("data-approved-textures", "1");
  confirm();
  await expect(field.locator("canvas")).toHaveAttribute("data-approved-textures", "2");
  const ability = { ...other, id: "S17", kind: "triggered_ability", ctl: "B", label: "Sapphire trigger",
    trace: { source: { ref: other.id } } };
  await fixture.publish(null, "active", [ability], [], [other]);
  const viewer = page.getByRole("region", { name: "Card viewer", exact: true });
  await viewer.getByLabel("Card viewer contents").selectOption("both");
  await expect(viewer.getByTestId("artwork-card-face")).toHaveAttribute("data-kind", "full_card");
  expect(lookups).not.toContain("S17");
  fixture.setLocalZones({ lib_n: 8, hand_n: 1 });
  fixture.showMotionEvents([{ id: 1, c: "card.draw", a: "A", s: "draw", pub: true,
    motion: { v: 1, kind: "draw", count: 1, ref: card.id } }]);
  await fixture.publish(null, "active", [], [], [other], [card]);
  await expect(page.locator('[data-fan-entry="A12"] img').first()).toHaveAttribute("src", /^data:image\/webp/);
  await expect.poll(() => lookups).toContain(card.id);
  await expect(field.locator("[data-library-visibility]")).toHaveCount(0);
  // A seat outside the viewer's private pack gets only the currently
  // public top. A subsequent hidden card must never be looked up.
  const open = { lib_n: 10, gy: [], public_top: true, known_top: [shared] };
  await fixture.publish(null, "active", [], [], [other], [card], open);
  const remote = field.locator("[data-zone-well='lib'][data-card-ref='B22']");
  await expect(remote).toHaveAttribute("data-saved-print", "true");
  expect(lookups).toContain(shared.id);
  await fixture.publish(null, "active", [], [], [other], [card], { lib_n: 10, gy: [] });
  await expect(remote).toHaveCount(0);
  expect(originalRequests).toEqual([]);
  expect(fixture.commands).toHaveLength(0);
});

for (const early of [false, true]) test("@browser-lifecycle @T35 remote land and cast reveal only decoded saved prints, chapter "
  + (early ? "before decode" : "after landing"), async ({ page }) => {
  await quietTable(page);
  await page.clock.install();
  await page.setViewportSize({ width: 1600, height: 900 });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const fixture = await table(page, { autoPass: false }, "C", "/tabletop");
  const land = { id: "C20", cid: "4c6a0c30", n: "Urza's Saga", t: "Enchantment Land — Urza’s Saga" };
  const spear = { id: "C93", cid: "8b27326f", n: "Shadowspear", t: "Legendary Artifact — Equipment" };
  const trigger = { ...land, id: "S4", kind: "triggered_ability", ctl: "C", label: "Saga trigger",
    trace: { source: { ref: land.id } } };
  const spell = { ...spear, id: "S5", kind: "spell", ctl: "C", trace: { origin: "hand" } };
  const pixels = [
    "UklGRjQAAABXRUJQVlA4ICgAAABwAQCdASoBAAEAAUAmJaACdAGIQAD+9j/YMttoff/JT/7yv9d2zAAA",
    "UklGRh4AAABXRUJQVlA4TBEAAAAvAAAAAAfQpEZ0q/+BiOh/AAA=",
  ];
  const reads: string[] = [], originals: string[] = [];
  const gates = new Map<string, () => void>();
  await page.route("**/api/v1/cards/*/image?**", route => {
    originals.push(route.request().url());
    return route.abort();
  });
  await page.route("**/artwork/status", route => route.fulfill({ json: {
    active: true, epoch: 1, saved_version: "one", approved_seats: ["C"],
  } }));
  await page.route("**/artwork/preload", route => route.fulfill({ json: { version: "one", originals: [], faces: [] } }));
  await page.route("**/artwork/image?**", async route => {
    const params = new URL(route.request().url()).searchParams;
    const ref = params.get("reference")!;
    reads.push(ref);
    expect(params.get("preview_width") ?? "976").toBe("976");
    const card = ref === "C20" ? land : spear;
    if (!gates.has(ref)) await new Promise<void>(resolve => gates.set(ref, resolve));
    const asset = card.cid.padStart(64, "0");
    if (ref === "C93") {
      expect(params.get("known")).toBe(asset);
      return route.fulfill({ json: { asset, png: null } });
    }
    await route.fulfill({ json: { asset, webp: pixels[card === land ? 0 : 1],
      card: { name: card.n, artwork_kind: "full_card", mana_cost: "", oracle_text: "", type_line: card.t, colors: [] } } });
  });
  const publish = (hand_n: number, bf: Record<string, JsonValue>[], stack: Record<string, JsonValue>[] = []) => {
    fixture.setAdditionalBoards({ C: { life: 40, in: 1, lib_n: 70, hand_n, bf } });
    return fixture.publish(null, "active", stack, [], []);
  };
  await publish(4, []);
  await page.getByLabel("Card viewer contents").selectOption("both");
  const field = page.getByTestId("meridian-field"), canvas = field.locator("canvas");
  await expect(field).toHaveAttribute("data-field-renderer", "webgl");
  expect(reads).toEqual([]);
  type Frame = { saved: string[]; mesh: string[]; pending: string[]; drop?: string; wrong: string[]; landFlip: boolean; castFlip: boolean; landed: boolean; tableau: boolean };
  await page.evaluate(webps => {
    const frames: Frame[] = [];
    (window as Window & { printFrames?: Frame[] }).printFrames = frames;
    function sample() {
      const refs = (attribute: string) => [...document.querySelectorAll<HTMLElement>("[data-scene-key][" + attribute + "]")]
        .map(node => node.dataset.cardRef!);
      const canvas = document.querySelector<HTMLCanvasElement>("[data-testid=meridian-field] canvas");
      const wrong: string[] = [];
      for (const img of document.querySelectorAll<HTMLImageElement>(
        "[data-zone-cue-ref], [data-tableau-ref] img, [data-slam-ref], [data-testid=artwork-card-face] img",
      )) {
        const ref = img.dataset.zoneCueRef ?? img.dataset.slamRef ?? img.closest<HTMLElement>("[data-tableau-ref]")?.dataset.tableauRef;
        const expected = ref === "C20" ? [webps[0]] : ref ? [webps[1]] : webps;
        if (!expected.some(pixels => img.src === "data:image/webp;base64," + pixels)
          || !img.complete || !img.naturalWidth) wrong.push(ref ?? "reader");
      }
      if (document.querySelector(".inspector-art-fallback")) wrong.push("reader fallback");
      if (canvas?.dataset.unreadyPrintDraws) wrong.push("unready mesh");
      frames.push({ saved: refs("data-saved-print"), pending: refs("data-print-pending"),
        mesh: canvas?.dataset.paintedPrints?.split(" ") ?? [], drop: canvas?.dataset.physicalDrop,
        landFlip: Boolean(document.querySelector("[data-fan-land=C20] [data-fan-sleeve]")),
        castFlip: Boolean(document.querySelector("[data-tableau-ref=S5] [data-fan-sleeve]")),
        landed: Boolean(document.querySelector("[data-landing=C20]")),
        tableau: Boolean(document.querySelector("[data-tableau-ref=S5][data-custom-print]")), wrong });
    }
    // Sample the actual mesh and contact markers between animation frames.
    const contacts = new MutationObserver(changes => {
      if (changes.some(change => change.attributeName === "data-physical-drop" || [...change.addedNodes].some(node =>
        node instanceof HTMLElement && (node.dataset.landing === "C20"
          || node.dataset.fanLand === "C20" || node.dataset.fanSleeve !== undefined)))) sample();
    });
    contacts.observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:["data-physical-drop"]});
    function frame() {
      sample();
      if (frames.length < 1600) requestAnimationFrame(frame);
      else contacts.disconnect();
    }
    requestAnimationFrame(frame);
  }, pixels);
  const frames = () => page.evaluate(() => (window as Window & { printFrames: Frame[] }).printFrames);
  // Keep the five-second artwork deadline independent of CI renderer speed.
  // Advance real app frames in small steps while the fixture controls decoding.
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 5_000));
  const advance = async <T,>(observe: () => T | Promise<T>) => {
    await page.clock.runFor(64);
    return observe();
  };
  fixture.showMotionEvents([
    { id: 170, c: "land.play", a: "C", pub: true, motion: { v: 1, kind: "land", ref: "C20" },
      entry_cues: { v: 1, cards: [{ ref: "C20", seat: "C" }] } },
    { id: 171, c: "stack.trigger", a: "C", pub: true, motion: { v: 1, kind: "stack", ref: "S4" } },
  ]);
  await publish(3, [land], [trigger]);
  await expect.poll(() => advance(() => gates.has("C20"))).toBe(true);
  await expect.poll(() => advance(async () => (await frames()).filter(frame => frame.pending.includes("C20")).length)).toBeGreaterThan(3);
  await expect(field.locator("[data-zone-cue-ref=C20]")).toHaveCount(0);
  // Chapter I can resolve before this public face finishes decoding.
  const chapter = () => {
    fixture.showMotionEvents([{ id: 175, c: "stack.resolve", a: "C", pub: true, motion: { v: 1, kind: "stack", ref: "S4" } }]);
    return publish(3, [land]);
  };
  if (early) await advance(chapter);
  await expect(field.locator("[data-waiting-land][data-landing-destination=C20]")).toHaveCount(1);
  gates.get("C20")!();
  await expect.poll(() => advance(async () => (await frames()).some(frame => frame.drop === "C20"))).toBe(true);
  await expect(canvas).toHaveAttribute("data-painted-prints", /C20/);
  await expect.poll(() => advance(async () => (await frames()).some(frame => frame.landed))).toBe(true);
  if (!early) {
    await expect(page.getByTestId("artwork-card-face").first()).toBeVisible();
    await advance(chapter);
  }
  fixture.showMotionEvents([{ id: 178, c: "stack.cast", a: "C", pub: true, motion: { v: 1, kind: "stack", ref: "S5" } }]);
  await advance(() => publish(2, [land], [spell]));
  await expect.poll(() => advance(() => gates.has("S5"))).toBe(true);
  await expect(field.locator("[data-tableau-ref=S5]")).toHaveCount(0);
  gates.get("S5")!();
  await expect.poll(() => advance(async () => (await frames()).some(frame => frame.tableau))).toBe(true);
  fixture.showMotionEvents([{ id: 181, c: "stack.resolve", a: "C", pub: true,
    motion: { v: 1, kind: "stack", ref: "S5", arrival: { ref: "C93", seat: "C", zone: "bf" } },
    entry_cues: { v: 1, cards: [{ ref: "C93", seat: "C" }] } }]);
  await advance(() => publish(2, [land, spear]));
  await expect.poll(() => advance(() => gates.has("C93"))).toBe(true);
  await expect.poll(() => advance(async () => (await frames()).some(frame => frame.mesh.includes("C93")))).toBe(true);
  gates.get("C93")!();
  await expect.poll(() => advance(async () => (await frames()).some(frame => frame.drop === "C93"))).toBe(true);
  const seen = await frames();
  const lift = seen.findIndex(frame => frame.landFlip);
  const fall = seen.findIndex(frame => frame.drop === "C20");
  expect(lift).toBeGreaterThanOrEqual(0);
  expect(fall).toBeGreaterThan(lift);
  expect(seen.findIndex(frame => frame.landed)).toBeGreaterThan(fall);
  expect(seen.some(frame => frame.castFlip)).toBe(true);
  expect(seen.some(frame => frame.landFlip && frame.mesh.includes("C20"))).toBe(false);
  expect(seen.flatMap(frame => frame.wrong)).toEqual([]);
  for (const ref of ["C20", "C93"]) {
    expect(seen.filter(frame => frame.drop === ref).every(frame => frame.saved.includes(ref) && frame.mesh.includes(ref))).toBe(true);
    expect(seen.some(frame => frame.pending.includes(ref) && frame.mesh.includes(ref))).toBe(false);
  }
  expect(reads).toEqual(["C20", "S5", "C93"]);
  expect(originals).toEqual([]);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T35 a resolved spell's expired artwork reference never selects an ordinary print", async ({ page }) => {
  await page.setViewportSize({ width: 1600, height: 900 });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const fixture = await table(page, { autoPass: false }, "C", "/tabletop");
  const spear = { id: "C93", cid: "8b27326f", n: "Shadowspear", t: "Legendary Artifact — Equipment" };
  const spell = { ...spear, id: "S5", kind: "spell", ctl: "C", trace: { origin: "hand" } };
  const ordinary = { id: "C94", cid: "c0000094", n: "Ordinary card", t: "Artifact" };
  const webp = "UklGRjQAAABXRUJQVlA4ICgAAABwAQCdASoBAAEAAUAmJaACdAGIQAD+9j/YMttoff/JT/7yv9d2zAAA";
  const lookups: string[] = [], originals: string[] = [];
  let confirm!: () => void;
  const arrival = new Promise<void>(resolve => { confirm = resolve; });
  await page.route("**/artwork/status", route => route.fulfill({ json: {
    active: true, epoch: 1, saved_version: "one", approved_seats: ["C"],
  } }));
  await page.route("**/artwork/preload", route => route.fulfill({ json: { version: "one", faces: [], originals: [] } }));
  await page.route("**/api/v1/cards/*/image?**", route => {
    originals.push(new URL(route.request().url()).pathname);
    return route.fulfill({ contentType: "image/webp", body: Buffer.from(webp, "base64") });
  });
  await page.route("**/artwork/image?**", async route => {
    const ref = new URL(route.request().url()).searchParams.get("reference")!;
    lookups.push(ref);
    // The actor already accepted the pass and retired S5, but its successor
    // projection has not reached this browser. This 200 is not a miss.
    if (ref === "S5") return route.fulfill({ json: { png: null } });
    if (ref === ordinary.id) return route.fulfill({ json: { png: null, missing: true } });
    await arrival;
    return route.fulfill({ json: { webp, asset: "a".repeat(64), card: {
      name: spear.n, artwork_kind: "full_card", type_line: spear.t, colors: [],
    } } });
  });
  const field = page.getByTestId("meridian-field"), canvas = field.locator("canvas");
  fixture.setAdditionalBoards({ C: { life: 40, in: 1, hand_n: 7, bf: [] } });
  await fixture.publish(null, "active", [], [], []);
  await expect(field).toHaveAttribute("data-field-renderer", "webgl");
  const expired = page.waitForResponse(r => r.url().includes("/artwork/image?reference=S5&"));
  fixture.showMotionEvents([{ id: 178, c: "stack.cast", a: "C", pub: true, motion: { v: 1, kind: "stack", ref: "S5" } }]);
  fixture.setAdditionalBoards({ C: { life: 40, in: 1, hand_n: 6, bf: [] } });
  await fixture.publish(null, "active", [spell], [], []);
  await (await expired).finished();
  const sample = () => page.evaluate(async () => {
    const bad: string[] = [];
    for (let frame = 0; frame < 5; frame++) {
      await new Promise(requestAnimationFrame);
      for (const node of document.querySelectorAll("[data-tableau-ref=S5], [data-slam-ref=S5], .inspector-art-fallback")) {
        bad.push(node.tagName);
      }
    }
    return bad;
  });
  expect(await sample()).toEqual([]);
  fixture.showMotionEvents([{ id: 181, c: "stack.resolve", a: "C", pub: true,
    motion: { v: 1, kind: "stack", ref: "S5", arrival: { ref: "C93", seat: "C", zone: "bf" } },
    entry_cues: { v: 1, cards: [{ ref: "C93", seat: "C" }] } }]);
  fixture.setAdditionalBoards({ C: { life: 40, in: 1, hand_n: 6, bf: [spear] } });
  await fixture.publish(null, "active", [], [], []);
  await expect.poll(() => lookups).toContain("C93");
  await expect(field.locator("[data-scene-key][data-card-ref=C93]")).toHaveAttribute("data-print-pending", "true");
  expect(await sample()).toEqual([]);
  confirm();
  await expect(canvas).toHaveAttribute("data-painted-prints", /C93/);
  expect(originals).toEqual([]);
  fixture.showMotionEvents([]);
  fixture.setAdditionalBoards({ C: { life: 40, in: 1, hand_n: 5, bf: [spear, ordinary] } });
  await fixture.publish(null, "active", [], [], []);
  await expect.poll(() => originals.length).toBeGreaterThan(0);
  expect([...new Set(originals)]).toEqual(["/api/v1/cards/c0000094/image"]);
  expect(lookups).toEqual(["S5", "C93", "C94"]);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T35 uses authorized full-card artwork on the canvas and removes it when the face is hidden", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  const webp = "UklGRjQAAABXRUJQVlA4ICgAAABwAQCdASoBAAEAAUAmJaACdAGIQAD+9j/YMttoff/JT/7yv9d2zAAA";
  const fullPrint = await page.evaluate(() => {
    const source = document.createElement("canvas");
    source.width = 976;
    source.height = 1363;
    const context = source.getContext("2d")!;
    context.fillStyle = "red";
    context.fillRect(0, 0, 976, 680);
    context.fillStyle = "blue";
    context.fillRect(0, 680, 976, 683);
    const nativeBitmap = window.createImageBitmap.bind(window);
    window.createImageBitmap = (async (...args: Parameters<typeof createImageBitmap>) => {
      const bitmap = await nativeBitmap(...args);
      if (args[0] instanceof HTMLImageElement && args[0].naturalWidth === 976 && args[0].src.startsWith("data:image/webp;")) {
        (window as Window & { boardPixels?: ImageBitmap }).boardPixels = bitmap;
      }
      return bitmap;
    }) as typeof createImageBitmap;
    return source.toDataURL("image/webp").split(",")[1];
  });
  const complete = { id: "A1", cid: "00000001", n: "Complete print", t: "Artifact" };
  const illustration = { id: "A2", cid: "00000002", n: "Illustration only", t: "Artifact" };
  await page.route("**/artwork/status", route => route.fulfill({
    json: { active: true, epoch: 1, saved_version: "1", approved_seats: ["A"] },
  }));
  await page.route("**/artwork/preload", route => route.fulfill({
    json: { version: "1", faces: [], originals: [] },
  }));
  await page.route(/\/api\/v1\/games\/[^/]+\/artwork\/image\?/, route => {
    const ref = new URL(route.request().url()).searchParams.get("reference");
    const card = ref === complete.id ? complete : illustration;
    return route.fulfill({
      json: { asset: card.cid.padStart(64, "0"), webp: card === complete ? fullPrint : webp, card: {
        name: card.n, artwork_kind: card === complete ? "full_card" : undefined,
        mana_cost: "", oracle_text: "", type_line: card.t, colors: [],
      } },
    });
  });
  await page.route(/\/api\/v1\/cards\/[^/]+\/image\?/, route =>
    route.fulfill({ contentType: "image/webp", body: Buffer.from(webp, "base64") }));
  await fixture.publish(null, "active", [], [complete, illustration]);
  const field = page.getByTestId("meridian-field");
  const canvas = field.locator("canvas");
  await expect(canvas).toHaveAttribute("data-approved-textures", "1");
  await expect(canvas).toHaveAttribute("data-texture-ready", "2");
  // An ImageBitmap ignores WebGL's unpack flip. Its first row must already
  // contain the bottom of the print while preserving every source pixel.
  expect(await page.evaluate(() => {
    const image = (window as Window & { boardPixels?: ImageBitmap }).boardPixels;
    if (!image) return;
    const probe = document.createElement("canvas").getContext("2d")!;
    probe.drawImage(image, 0, 0);
    return [image.width, image.height, probe.getImageData(0, 0, 1, 1).data[2] > 245];
  })).toEqual([976, 1363, true]);
  await field.getByRole("button", { name: "Inspect Complete print" }).focus();
  const viewer = page.getByRole("region", { name: "Card viewer", exact: true });
  await viewer.getByLabel("Card viewer contents").selectOption("both");
  await expect(viewer.getByTestId("artwork-card-face")).toHaveAttribute("data-kind", "full_card");

  await fixture.publish(null, "active", [], [{ id: complete.id, n: "?", fd: 1 }, illustration]);
  await expect(canvas).toHaveAttribute("data-approved-textures", "0");
  await expect(canvas).toHaveAttribute("data-texture-ready", "1");
  await expect(viewer).not.toContainText(complete.n);
  await expect.poll(() => page.evaluate(() =>
    (window as Window & { boardPixels?: ImageBitmap }).boardPixels?.width)).toBe(0);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T34 current power and toughness scale with the slab and keep marked damage clear", async ({page}) => {
  test.setTimeout(180000);
  const f = await table(page, { autoPass: false }, "A", "/tabletop");
  const cards = [
    {id:"A08",n:"Carrion Feeder",t:"Creature",p:123,q:123,ctr:{"+1/+1":122}},
    {id:"A09",n:"Mikaeus, the Unhallowed",t:"Creature",p:5,q:5,dmg:4},
    {id:"A18",n:"Walking Ballista",t:"Artifact Creature",p:120,q:120,dmg:9},
  ];
  await f.publish(null,"active",[],cards,cards.map(c => ({ ...c, id: c.id.replace("A","B") })),[]);
  const field=page.getByTestId("meridian-field");
  const badges=field.locator("[data-power-toughness]");
  await expect(badges).toHaveCount(6);
  for (const [width,height] of [[3840,2160],[2560,1440],[1920,1080],[1366,768],[1280,800],[390,844],[360,800]]) {
    await page.setViewportSize({width,height});
    await expect.poll(()=>badges.evaluateAll((nodes,h) => {
      const marked=nodes.flatMap(badge=>[...badge.parentElement!.querySelectorAll('[title$="damage marked"]')]);
      const free=nodes.every(badge=>{
        const b=badge.getBoundingClientRect(),font=parseFloat(getComputedStyle(badge).fontSize);
        if (b.height > font*1.95 || b.left < 0 || b.bottom > h) return false;
        const text = document.createRange();
        text.selectNodeContents(badge.firstElementChild ?? badge);
        const lines = [...text.getClientRects()];
        if (!lines.length || lines.some(line => line.left < b.left - 1 || line.right > b.right + 1 || Math.abs(line.top-lines[0].top)>1)) return false;
        return marked.every(mark=>{
          const r=mark.getBoundingClientRect();
          return r.left >= b.right || r.top >= b.bottom || r.right <= b.left || r.bottom <= b.top;
        });
      });
      const short=nodes.filter(n=>n.textContent==="5/1");
      return free && marked.length===0 && nodes.filter(n=>n.textContent==="120/111").length===2 && nodes.filter(n=>n.querySelector("[data-remaining-toughness]")).length===4 && short.length===2 && short.every(el=>
        parseFloat(getComputedStyle(el).fontSize) >= (window.innerWidth < 600 ? 9 : h*.014));
    },height), {timeout: 45_000, message: "Badge geometry at " + width + "x" + height}).toBe(true);
  }
  expect(f.commands).toHaveLength(0);
});

test("@browser-lifecycle @T34 fast cast and resolution share one update and land on the resting mesh", async ({page}) => {
  test.setTimeout(105000);
  await page.clock.install();
  await page.setViewportSize({width:1366,height:768});
  await page.emulateMedia({reducedMotion:"no-preference"});
  const fixture = await table(page,{autoPass:false},"A","/tabletop");
  const card = {id:"A08",cid:"0000afee",n:"Carrion Feeder",t:"Creature",m:"{B}",mv:1,p:1,q:1,colors:["B"]};
  fixture.setDefinitions([card]);
  await page.route("**/api/v1/cards/*/image?**",r=>r.fulfill({contentType:"image/svg+xml",
    body:'<svg xmlns="http://www.w3.org/2000/svg" width="488" height="680"><rect width="488" height="680" fill="#3c2441"/></svg>'}));
  await fixture.publish(null,"active",[],[],[],[card]);
  const field=page.getByTestId("meridian-field");
  await expect(field.locator("canvas:not([data-terrain-bridge])")).toHaveAttribute("data-environment",/.+/);
  await expect(page.locator("[data-fan-entry='A08']")).toBeVisible();
  await field.evaluate(root => {
    const samples:string[]=[];
    (window as Window & {instantLanding?:string[]}).instantLanding=samples;
    root.addEventListener("meridian-touchdown",event=>{
      const ref=(event as CustomEvent<string>).detail;
      samples.push([ref,root.querySelector("canvas:not([data-terrain-bridge])")?.dataset.physicalDrop,
        root.querySelector("[data-direct-arrival]")?.getAttribute("data-slam-ref")].join("/"));
    });
  });
  fixture.showMotionEvents([
    { id:91,c:"stack.cast",a:"A",pub:true,s:"Cast Carrion Feeder." },
    { id:92,c:"stack.resolve",a:"A",pub:true,s:"Resolved Carrion Feeder.",
      motion:{v:1,kind:"stack",ref:"S2"},entry_cues:{v:1,cards:[{seat:"A",ref:"A08"}]} },
  ]);
  await publishOnFreshFrames(page,()=>fixture.publish(null,"active",[],[card],[],[]));
  await expect.poll(()=>page.evaluate(()=>(window as Window & {instantLanding?:string[]}).instantLanding), {timeout:30000}).toEqual(["A08/A08/S2"]);
  await expect(field.locator("[data-direct-arrival]")).toHaveCount(0);
  await expect(field.locator("[data-card-ref='A08'][data-scene-key]")).toBeVisible();
  expect(fixture.commands).toHaveLength(0);
});

for (const mode of ["held", "fast pass", "one packet", "delayed print", "reduced motion"]) {
  test("@browser-lifecycle @T34 commander travels from its well through the stack · " + mode, async ({ page }) => {
    await page.clock.install();
    await page.emulateMedia({ reducedMotion: mode === "reduced motion" ? "reduce" : "no-preference" });
    await page.setViewportSize({ width: 1366, height: 768 });
    await quietTable(page);
    const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
    const card = { id: "A17", cid: "b7000017", n: "Captain", cmd: 1, t: "Legendary Creature", m: "{W}", p: 2, q: 2 };
    const spell = { ...card, id: "S2", kind: "spell", ctl: "A", trace: { origin: "command" } };
    const cast = { id: 1, c: "stack.cast", a: "A", pub: true };
    const stack = { v: 1, kind: "stack", ref: "S2" };
    const arrive = { ref: card.id, seat: "A", zone: "bf" };
    const resolve = { id: 2, c: "stack.resolve", a: "A", pub: true,
      entry_cues: { v: 1, cards: [arrive] }, motion: { ...stack, arrival: arrive } };
    await page.route("**/api/v1/cards/*/image?**", route => route.fulfill({ contentType: "image/svg+xml",
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="744" height="1040"><rect width="744" height="1040" fill="#ab6c21"/></svg>' }));
    let waiting = false, release!: () => void;
    if (mode === "delayed print") {
      const gate = new Promise<void>(resolve => { release = resolve; });
      await page.route("**/artwork/status", r => r.fulfill({ json: {
        active: true, epoch: 1, saved_version: "one", approved_seats: ["A"] } }));
      await page.route("**/artwork/preload", r => r.fulfill({ json: { version: "one", originals: [], faces: [] } }));
      await page.route("**/artwork/image?**", async r => {
        if (new URL(r.request().url()).searchParams.get("reference") === spell.id) { waiting = true; await gate; }
        await r.fulfill({ json: { missing: true, png: null } });
      });
    }
    fixture.setDefinitions([card]);
    fixture.setLocalZones({ cmd: [card] });
    await fixture.publish(null);
    const field = page.getByTestId("meridian-field");
    await expect(field).toBeVisible();
    await expect(field).toHaveAttribute("data-field-renderer", "webgl");
    const well = (await field.locator("[data-seat=A] [data-zone-well=cmd]").boundingBox())!;
    // Sample the compositor's actual first and last frames, including the
    // handoff if the live stack resolves during the command-zone lift.
    await field.evaluate((root, fast) => {
      root.addEventListener("meridian-touchdown", event => {
        root.setAttribute("data-test-contact", (root.getAttribute("data-test-contact") ?? "") + (event as CustomEvent).detail);
      });
      new MutationObserver(records => {
        for (const record of records) for (const node of record.addedNodes) {
          if (!(node instanceof HTMLElement)) continue;
          const key = node.dataset.tableauRef === "S2" ? "rise" : node.dataset.expressCast === "A17" ? "approach"
            : node.dataset.slamRef === "S2" ? "drop" : null;
          if (!key) continue;
          const animation = node.getAnimations()[0];
          if (!(animation?.effect instanceof KeyframeEffect) || !node.parentElement) continue;
          const matrix = new DOMMatrix(String(animation.effect.getKeyframes()[0].transform));
          const parent = node.parentElement.getBoundingClientRect();
          const x = parent.left + parseFloat(node.style.left) + parseFloat(node.style.width) / 2;
          const y = parent.top + parseFloat(node.style.top) + parseFloat(node.style.height) / 2;
          root.setAttribute("data-test-" + key, JSON.stringify({ x, y, fromX: x + matrix.m41, fromY: y + matrix.m42,
            progress: animation.effect.getComputedTiming().progress ?? 0 }));
          if (fast && key === "rise") {
            animation.pause();
            animation.currentTime = Number(animation.effect.getTiming().duration) * .4;
          }
        }
      }).observe(root, { childList: true, subtree: true });
    }, mode === "fast pass");
    fixture.setLocalZones({ cmd: [] });
    const onStack = field.locator("[data-tableau-ref=S2]");
    if (mode === "held" || mode === "fast pass") {
      fixture.showMotionEvents([{ ...cast, motion: stack }]);
      await publishOnFreshFrames(page, () => fixture.publish(null, "active", [spell]));
      await expect(onStack).toBeVisible();
      await expect(field).toHaveAttribute("data-test-rise", /.+/);
      if (mode === "held") await expect(onStack).not.toHaveAttribute("data-flight-ref");
      fixture.showMotionEvents([resolve]);
    } else if (mode === "delayed print") {
      fixture.showMotionEvents([{ ...cast, motion: stack }]);
      await publishOnFreshFrames(page, () => fixture.publish(null, "active", [spell]));
      await expect.poll(() => waiting).toBeTruthy();
      fixture.showPriority("B");
      fixture.showMotionEvents([]);
      await fixture.publish(null, "active", [spell]);
      await expect(onStack).toHaveCount(0);
      fixture.showMotionEvents([resolve]);
    } else fixture.showMotionEvents([cast, { ...resolve, motion: stack }]);
    try {
      await publishOnFreshFrames(page, () => fixture.publish(null, "active", [], [card]));
    } finally {
      if (mode === "delayed print") release();
    }
    if (mode === "reduced motion") {
      await expect(field).not.toHaveAttribute("data-test-approach");
      await expect(field).not.toHaveAttribute("data-test-drop");
    } else {
      await expect(field).toHaveAttribute("data-test-contact", card.id, {timeout: 30_000});
      const lift = JSON.parse((await field.getAttribute(mode === "held" ? "data-test-rise" : "data-test-approach"))!);
      const drop = JSON.parse((await field.getAttribute("data-test-drop"))!);
      expect(Math.abs(lift.fromX - well.x - well.width / 2)).toBeLessThan(2);
      expect(Math.abs(lift.fromY - well.y - well.height / 2)).toBeLessThan(2);
      expect(Math.hypot(lift.fromX - lift.x, lift.fromY - lift.y)).toBeGreaterThan(60);
      expect(Math.hypot(drop.fromX - lift.x, drop.fromY - lift.y)).toBeLessThan(3);
      if (mode === "fast pass") expect(lift.progress).toBeCloseTo(.4, 1);
    }
    await expect(field.locator("[data-card-ref=A17][data-scene-key]")).toBeVisible();
    await expect(field.locator("[data-landing-destination],[data-tableau-ref],[data-express-cast]")).toHaveCount(0);
    expect(fixture.commands).toHaveLength(0);
  });
}

test("@T34 @T35 an approved ordinary spell keeps its cast position through a delayed destination lookup", async ({ page }) => {
  await page.setViewportSize({ width: 844, height: 390 });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const feeder = { id: "A08", n: "Carrion Feeder", cid: "a0000018", t: "Creature", m: "{B}" };
  const spell = { ...feeder, id: "S2", kind: "spell", ctl: "A", trace: { origin: "hand" } };
  const field = page.getByTestId("meridian-field");
  await page.route("**/api/v1/cards/*/image?**", route => route.fulfill({ contentType: "image/svg+xml",
    body: '<svg xmlns="http://www.w3.org/2000/svg" width="744" height="1040"><rect width="744" height="1040" fill="#391639"/></svg>' }));
  await page.route("**/artwork/status", route => route.fulfill({ json: {
    active: true, epoch: 1, saved_version: "one", approved_seats: ["A"] } }));
  await page.route("**/artwork/preload", route => route.fulfill({ json: { version: "one", originals: [], faces: [] } }));
  let release!: () => void;
  let requested = false;
  const check = new Promise<void>(resolve => { release = resolve; });
  await page.route("**/artwork/image?**", async route => {
    if (new URL(route.request().url()).searchParams.get("reference") === feeder.id) { requested = true; await check; }
    await route.fulfill({ json: { missing: true, png: null } });
  });
  await fixture.publish(null);
  await expect(field).toHaveAttribute("data-field-renderer", "webgl");
  await expect(field.locator("canvas")).toHaveAttribute("data-environment", /.+/);
  fixture.showMotionEvents([{ id: 1, c: "stack.cast", pub: true, a: "A", motion: { v: 1, kind: "stack", ref: "S2" } }]);
  await fixture.publish(null, "active", [spell]);
  const onStack = field.locator("[data-tableau-ref=S2]");
  await expect(onStack).toBeVisible();
  await expect.poll(() => onStack.evaluate(el => el.querySelector("img")!.naturalWidth)).toBeGreaterThan(0);
  await expect(onStack).not.toHaveAttribute("data-flight-ref");
  const start = await onStack.boundingBox();
  expect(start).toBeTruthy();
  await field.evaluate(root => {
    const contacts: string[] = [];
    // Observe before the server response. The existing ordinary face can
    // start and land while a redundant artwork lookup is still pending.
    new MutationObserver(records => {
      for (const r of records) for (const node of r.addedNodes) {
        if (!(node instanceof HTMLElement)) continue;
        if (node.dataset.landing) contacts.push(node.dataset.landing);
        if (node.dataset.slamRef !== "S2") continue;
        const first = node.getAnimations()[0]?.effect as KeyframeEffect | undefined;
        const transform = new DOMMatrix(String(first?.getKeyframes()[0].transform ?? "none"));
        const box = node.parentElement!.getBoundingClientRect();
        const style = node.style;
        root.setAttribute("data-test-origin", JSON.stringify({
          x: box.x + parseFloat(style.left) + parseFloat(style.width) / 2 + transform.m41,
          y: box.y + parseFloat(style.top) + parseFloat(style.height) / 2 + transform.m42,
        }));
      }
      root.setAttribute("data-test-contacts", contacts.join(","));
    }).observe(root, { childList: true, subtree: true });
  });
  fixture.showMotionEvents([{ id: 2, c: "stack.resolve", pub: true, a: "A", motion: { v: 1, kind: "stack", ref: "S2",
    arrival: { ref: "A08", zone: "bf", seat: "A" } } }]);
  try {
    await fixture.publish(null, "active", [], [feeder]);
    await expect(onStack).toHaveCount(0);
    await expect.poll(() => requested).toBeTruthy();
    await expect(field).toHaveAttribute("data-test-origin", /.+/);
    const origin = JSON.parse((await field.getAttribute("data-test-origin"))!);
    expect(Math.abs(origin.x - start!.x - start!.width / 2)).toBeLessThan(2);
    expect(Math.abs(origin.y - start!.y - start!.height / 2)).toBeLessThan(2);
    await expect(field.locator("[data-print-pending][data-card-ref=A08]")).toHaveCount(0);
    fixture.showPriority("B");
    fixture.showMotionEvents([]);
    await fixture.publish(null, "active", [], [feeder]);
    await expect(field).toHaveAttribute("data-test-contacts", "A08");
    await expect(field.locator("[data-card-ref=A08][data-scene-key]")).toBeVisible();
  } finally { release(); }
  await expect(field.locator("[data-landing-destination], [data-departing-face]")).toHaveCount(0);
  await expect(field).toHaveAttribute("data-test-contacts", "A08");
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T34 uses the resting mesh for mana-scaled contact and leaves no flash with motion off", async ({ page }) => {
  await page.clock.install();
  test.setTimeout(120_000);
  await page.setViewportSize({width:1366,height:768});
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const fixture=await table(page,{autoPass:false},"A","/tabletop");
  await page.route("**/api/v1/cards/*/image?**",route=>route.fulfill({
    contentType:"image/svg+xml",
    body:'<svg xmlns="http://www.w3.org/2000/svg" width="744" height="1040"><rect width="744" height="1040" fill="#243f49"/></svg>',
  }));
  const field=page.getByTestId("meridian-field");
  const cards=[1,8,3].map((mv,i)=>({id:"A"+(34+i),cid:"abc0300"+i,n:"Sky Relic "+i,m:"{"+mv+"}",mv,t:"Artifact"}));
  const commit=(count:number,stack:Record<string,JsonValue>[])=>fixture.publish(null,"active",stack,cards.slice(0,count),[],
    cards.slice(count+(stack.length?1:0)));
  fixture.setDefinitions(cards);
  await commit(0,[]);
  await expect(field).toHaveAttribute("data-field-renderer","webgl");
  await expect(field.locator("canvas")).toHaveAttribute("data-environment",/.+/);
  type Row={ref?:string;shake?:number;error?:number;mesh?:string;at?:string;ready?:boolean};
  await field.evaluate(root=>{
    const receipt:Row[]=[];
    (window as Window & {landings?:Row[]}).landings=receipt;
    new MutationObserver(records=>{
      for(const record of records){
        if(record.type==="attributes" && record.target instanceof HTMLElement){
          if(record.target.dataset.handoff)receipt.push({ready:record.target.dataset.handoff==="painted"});
          continue;
        }
        for(const el of record.addedNodes){
          if(!(el instanceof HTMLElement)||!el.dataset.landing)continue;
          const ref=el.dataset.landing;
          const a=el.getBoundingClientRect();
          const b=root.querySelector('[data-card-ref="'+ref+'"][data-scene-key]')?.getBoundingClientRect();
          const error=b?Math.hypot(a.left+a.width/2-b.left-b.width/2,a.top+a.height/2-b.top-b.height/2):Infinity;
          receipt.push({ref,error,mesh:root.querySelector("canvas")?.dataset.physicalDrop,shake:Number(el.dataset.shake),at:el.dataset.projected});
        }
      }
    }).observe(root,{childList:true,subtree:true,attributes:true,attributeFilter:["data-handoff"]});
  });
  const result=()=>page.evaluate(()=>(window as Window & {landings?:Row[]}).landings!);
  for(const [i,c] of cards.entries()){
    const ref="S"+(i+2);
    if(i===2)await page.emulateMedia({reducedMotion:"reduce"});
    fixture.showMotionEvents([{id:10+i*2,c:"stack.cast",pub:true,a:"A",motion:{v:1,kind:"stack",ref}}]);
    await publishOnFreshFrames(page, () => commit(i,[{...c,id:ref,ctl:"A",kind:"spell",trace:{origin:"hand"}}]));
    if(i<2)await expect(field.locator("[data-tableau-ref]")).toBeVisible();
    fixture.showMotionEvents([{id:11+i*2,c:"stack.resolve",pub:true,a:"A",
      motion:{v:1,kind:"stack",ref,arrival:{seat:"A",zone:"bf",ref:c.id}},
      entry_cues:{v:1,cards:[{seat:"A",ref:c.id}]}}]);
    await publishOnFreshFrames(page, () => commit(i+1,[]));
    // Under software WebGL a frame can take longer than the physical
    // contact window. Wait for the recorded paint, including its rebound.
    if (i < 2) await expect.poll(async () => (await result()).filter(x => x.ready).length,
      { timeout: 25_000 }).toBe(i+1);
    await expect(field.locator('[data-card-ref="'+c.id+'"][data-scene-key]')).toBeVisible();
  }
  await expect(field.locator("[data-landing],[data-slam-ref],[data-physical-drop]")).toHaveCount(0);
  const hits=(await result()).filter(row=>row.ref);
  expect(hits.map(x=>x.ref)).toEqual(["A34","A35"]);
  expect(hits.filter(x=>x.at!=="true" || x.ref!==x.mesh || !(x.error! < 2))).toEqual([]);
  expect(hits[1].shake!).toBeGreaterThan(hits[0].shake!);
  expect(fixture.commands).toHaveLength(0);
});

for (const mode of ["play", "skip", "reduced"]) {
  test("@browser-lifecycle @T14 @T29 lethal first strike commander damage before the result · " + mode, async ({ page }) => {
    test.slow();
    await page.clock.install();
    await page.setViewportSize({ width: 1366, height: 768 });
    await page.emulateMedia({ reducedMotion: mode === "reduced" ? "reduce" : "no-preference" });
    await quietTable(page);
    const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
    const attacker = { id: "A17", cid: "b7000017", cmd: 1, n: "Sram, Senior Edificer", t: "Legendary Creature",
      p: 7, q: 7, tap: 1, k: ["First strike"] };
    const opponent = (life: number, amount: number) => ({ life, lib_n: 74, gy: [],
      cmd_dmg: [{ cid: attacker.cid, owner: "A", n: attacker.n, amount }] });
    await page.route("**/api/v1/cards/*/image?**", route => route.fulfill({ contentType: "image/svg+xml",
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="744" height="1040"><rect width="744" height="1040" fill="#a98d59"/></svg>' }));
    fixture.setDefinitions([attacker]);
    fixture.showTurn("A", "combat", "combat_damage", 15);
    await fixture.publish(null, "active", [], [attacker], undefined, [], opponent(18, 18));
    const field = page.getByTestId("meridian-field");
    const canvas = field.locator("canvas:not([data-terrain-bridge])");
    const skip = page.getByRole("button", { name: "Skip to result" });
    const banner = page.getByTestId("game-over-banner");
    await expect(canvas).toHaveAttribute("data-painted-prints", /A17/, { timeout: 30_000 });
    await expect(field.locator("[data-card-ref=A17][data-scene-key]")).toBeVisible();
    await canvas.evaluate(node => node.addEventListener("meridian-impact-sparks", event => {
      const { seat, source, key } = (event as CustomEvent).detail;
      node.setAttribute("data-test-contacts", (node.getAttribute("data-test-contacts") ?? "") + [seat, source, key].join("/"));
    }));
    const rail = page.locator("[data-meridian-rail]");
    const railX = (await rail.boundingBox())!.x;
    await page.clock.pauseAt(await page.evaluate(() => Date.now() + 5000));
    fixture.setWinner("A");
    fixture.setOpponentEliminated(true);
    fixture.showMotionEvents([
      { id: 20, c: "combat.damage", a: "A", pub: true, motion: { v: 1, kind: "hits", turn: 15, step: 1, firstStrike: true,
        hits: [{ amount: 7, source: { kind: "card", ref: "A17" }, recipient: { kind: "seat", ref: "B" } }] } },
      { id: 21, c: "player.eliminated", pub: true, a: "B" }, { id: 22, c: "game.win", pub: true, a: "A" },
    ]);
    await fixture.publish(null, "complete", [], [attacker], undefined, [], opponent(11, 25));
    await page.clock.runFor(64);
    await expect(field).toHaveAttribute("inert", "");
    if (mode !== "reduced") {
      await expect(skip).toBeVisible();
      await expect(banner).toHaveCount(0);
      await expect(field.getByTestId("commander-damage-B")).toContainText("18");
      await expect(field.locator("[data-damage-source=A17][data-first-strike=true]")).toHaveAttribute("data-contact-mode", "flight");
      if (mode === "skip") await skip.press("Enter");
      else {
        const capture = async (name: string) => {
          if (process.env.MTG_TABLETOP_EVIDENCE_DIR) {
            await page.screenshot({ path: process.env.MTG_TABLETOP_EVIDENCE_DIR + "/final-" + name + ".png" });
          }
        };
        await page.clock.runFor(300);
        await capture("advance");
        await page.clock.runFor(220);
        await capture("contact");
        await expect(canvas).toHaveAttribute("data-test-contacts", "B/A17/20/0");
        await expect(field.getByTestId("commander-damage-B")).toContainText("25");
        await page.clock.runFor(490);
        await expect(canvas).toHaveAttribute("data-figure-emote", "defeat");
        await capture("defeat");
        await page.clock.runFor(715);
        await expect(canvas).toHaveAttribute("data-figure-emote", "celebrate");
        await capture("victory");
        await expect(banner).toHaveCount(0);
        await page.clock.fastForward(1250);
      }
    }
    await page.clock.resume();
    await expect(banner).toContainText("You win!");
    await expect(skip).toHaveCount(0);
    if (mode !== "play") await expect(canvas).not.toHaveAttribute("data-test-contacts");
    await expect(field.locator("[data-meridian-plinth][data-player-ref=B] strong")).toHaveText("11");
    await expect(field.getByTestId("commander-damage-B")).toContainText("25");
    expect((await rail.boundingBox())!.x).toBeCloseTo(railX, 0);
    expect(fixture.commands).toHaveLength(0);
  });
}

test("@browser-lifecycle @T14 victory preserves the final opponent board without a playable hand", async ({ page }) => {
  await page.setViewportSize({width: 1440, height: 840});
  const fixture = await table(page, {}, "A", "/tabletop");
  fixture.setLocalZones({turns_begun: 13, life: 29});
  fixture.showTurn("A", "combat", "combat_damage", 25);
  const bear = { id: "B91", n: "Grizzly Bears", p: 2, q: 2, t: "Creature" };
  const angel = { id: "A75", n: "Serra Angel", p: 4, q: 4, t: "Creature" };
  await fixture.publish(null, "active", [], [angel], [bear], [{ id: "A90", n: "Plains" }]);
  await expect(page.locator('[data-scene-key][data-card-ref="B91"]')).toHaveCount(1);
  await captureChoiceDock(page, "victory-active");
  const field = page.getByTestId("meridian-field");
  const rail = page.locator("[data-meridian-rail]");
  const before = await field.boundingBox();
  const railBefore = await rail.boundingBox();
  fixture.setWinner("A", {multiplayer: true});
  fixture.setOpponentEliminated(true);
  fixture.showMotionEvents([{id: 12, c: "combat.damage", pub: true, a: "A", s: "Serra Angel dealt 4 combat damage to Seat B."}]);
  await fixture.publish(null, "complete", [], [angel], [], [], {life: 0, lib_n: 72, gy: []});
  await expect(page.getByTestId("game-over-banner")).toContainText("You win!");
  const end = page.locator("[data-meridian-final][inert]");
  await expect(end.locator('[data-card-ref="B91"]')).toHaveCount(1);
  await expect(end.locator('[data-card-ref="A75"]')).toHaveCount(1);
  await expect(page.getByTestId("tabletop-hand")).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Leave room" })).toBeEnabled();
  await captureChoiceDock(page, "victory-result");
  await expect(rail).toBeVisible();
  await expect(rail.getByTestId("activity-panel")).toBeVisible();
  expect((await field.boundingBox())!.width).toBeCloseTo(before!.width, 0);
  expect((await field.boundingBox())!.height).toBeCloseTo(before!.height, 0);
  expect((await rail.boundingBox())!.x).toBeCloseTo(railBefore!.x, 0);
  const result = page.getByTestId("game-over-banner");
  await expect(result).toContainText("Multiplayer Commander");
  await expect(result).toContainText("Turn 13");
  await expect(result).toContainText("Combat Damage");
  await expect(result).toContainText("Serra Angel dealt 4 combat damage");
  await result.getByRole("button", {name: "View final table"}).click();
  await expect(result.getByRole("button", {name: "Leave room"})).toHaveCount(0);
  await captureChoiceDock(page, "victory-board");
  await result.getByRole("button", {name: "Show result"}).click();
  await expect(result.getByRole("button", {name: "Leave room"})).toBeVisible();
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T14 an empty victory board keeps the terminal actions", async ({page})=>{
  await page.addInitScript(id=>localStorage.setItem("np:tabletop:v1:"+id,JSON.stringify({environment:"grove"})),guestId);
  const fixture=await table(page,{},"A","/tabletop");
  await fixture.publish(null,"active",[],[],[]);
  await expect(page.locator("[data-meridian-avatar]")).toHaveCount(4);
  fixture.setWinner("C", {multiplayer: true});
  await fixture.publish(null,"complete",[],[],[]);
  await expect(page.getByTestId("game-over-banner")).toContainText("Seat C wins");
  await expect(page.locator('[data-meridian-final="grove"]')).toBeVisible();
  await expect(page.locator("[data-meridian-avatar]")).toHaveCount(0);
  await expect(page.locator("[data-meridian-final] canvas")).toHaveAttribute("data-painted","true");
  for(const size of [{width:1366,height:768},{width:390,height:844}]) {
    await page.setViewportSize(size);
    await captureChoiceDock(page, "loss-" + size.width);
    for(const name of ["Start a new game","Leave room"]){
      await expect(page.getByRole("button",{name,exact:true})).toBeInViewport({ratio:1});
    }
  }
  expect(fixture.commands).toHaveLength(0);
});

for (const ending of ["win", "draw", "observer"] as const) {
  test("@browser-lifecycle @T14 final duel with reduced motion · " + ending, async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.setViewportSize({ width: 1366, height: 768 });
    const fixture = await table(page, {}, "A", "/tabletop");
    fixture.setLocalZones({ turns_begun: 7, life: 11 });
    fixture.showTurn("A", "combat", "combat_damage", 13);
    const board = [{ id: "A21", n: "Serra Angel", p: 4, q: 4, t: "Creature" }];
    await fixture.publish(null, "active", [], board);
    await expect(page.getByTestId("meridian-field")).toBeVisible();
    fixture.setWinner(ending === "draw" ? null : ending === "observer" ? "B" : "A", { draw: ending === "draw", observer: ending === "observer" });
    fixture.showMotionEvents([{ id: 71, c: "combat.damage", pub: false, a: "A", s: "Private event" }], false);
    await fixture.publish(null, "complete", [], board);
    const result = page.getByTestId("game-over-banner");
    await expect(result).toContainText(ending === "win" ? "You win!" : ending === "draw" ? "ended in a draw" : "Seat B wins.");
    await expect(result).toContainText("Commander duel");
    await expect(result).not.toContainText("Private event");
    await expect(result.getByRole("button", {name: "Start a new game"})).toHaveCount(ending === "observer" ? 0 : 1);
    await expect(result.getByRole("button", {name: "Leave room"})).toBeEnabled();
    expect(await result.evaluate(element => element.getAnimations({subtree: true}).length)).toBe(0);
    await expect(page.locator("[data-meridian-final]")).toBeVisible();
    await expect(page.locator("[data-meridian-rail]")).toBeVisible();
    await captureChoiceDock(page, "duel-" + ending);
    expect(fixture.commands).toHaveLength(0);
  });
}

test("@browser-lifecycle @T19 returns the same GPU buffer count after table and portrait resizes", async ({ page }) => {
  // Exclude periodic character gestures while measuring settled resource counts.
  await page.emulateMedia({ reducedMotion: "reduce" });
  test.setTimeout(60_000);
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.addInitScript(id => {
    localStorage.setItem("np:tabletop:v1:" + id, JSON.stringify({ environment: "quiet" }));
    const runtime = window as Window & { tableBuffers?: { live: number; draws: number } };
    const seen = new WeakSet<WebGLBuffer>();
    const counters = runtime.tableBuffers = { live: 0, draws: 0 };
    const prototype = WebGL2RenderingContext.prototype;
    const create = prototype.createBuffer;
    const remove = prototype.deleteBuffer;
    const draw = prototype.drawElements;
    prototype.createBuffer = function () {
      const buffer = create.call(this);
      if (buffer && this.canvas instanceof HTMLCanvasElement && this.canvas.closest("#meridian-battlefield")) {
        seen.add(buffer);
        counters.live++;
      }
      return buffer;
    };
    prototype.deleteBuffer = function (buffer) {
      if (buffer && seen.delete(buffer)) counters.live--;
      remove.call(this, buffer);
    };
    prototype.drawElements = function (...args) {
      if (this.canvas instanceof HTMLCanvasElement && this.canvas.closest("#meridian-battlefield")) counters.draws++;
      draw.apply(this, args);
    };
  }, guestId);
  const fixture = await table(page, {}, "A", "/tabletop");
  fixture.setAdditionalBoards({ C: { life: 40, in: 1 }, D: { life: 40, in: 1 } });
  await fixture.publish(null, "active");
  const field = page.getByTestId("meridian-field");
  const count = () => page.evaluate(() => (window as Window & { tableBuffers?: { live: number; draws: number } }).tableBuffers!);
  const settled = async (seats: number) => {
    await expect(field).toHaveAttribute("data-field-renderer", "webgl");
    await expect(field.locator("[data-meridian-avatar]")).toHaveCount(seats);
    await expect.poll(async () => {
      const sample = await count();
      await page.waitForTimeout(525);
      const next = await count();
      return next.live > 0 && next.draws > 0 && sample.draws === next.draws && sample.live === next.live;
    }, { timeout: 10000 }).toBe(true);
    return count();
  };
  const initial = await settled(4);
  for (const [width, height, seats] of [[1920, 1080, 4], [3840, 2160, 4], [390, 844, 2], [1366, 768, 4]]) {
    await page.setViewportSize({ width, height });
    const current = await settled(seats);
    if (seats === 2) expect(current.live).toBeLessThan(initial.live);
    if (width === 1366) expect(current.live).toEqual(initial.live);
  }
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T19 caps tabletop supersampling and applies the correct 4K renderer budget", async ({ page }) => {
  await quietTable(page);
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  await fixture.publish(null, "active");
  const field = page.getByTestId("meridian-field");
  const canvas = field.locator("canvas:not([data-terrain-bridge])");
  await expect(field).toHaveAttribute("data-field-renderer", "webgl");
  const buffer = () => canvas.evaluate((node: HTMLCanvasElement) => ({
    css: [node.clientWidth, node.clientHeight], backing: [node.width, node.height], software: node.dataset.softwareRasterizer === "true",
  }));
  const matchesBudget = async (size: "desktop" | "large" | "mobile") => {
    const { css, backing, software } = await buffer();
    const pixels = css[0] * css[1];
    const ratio = Math.max(software ? .625 : 1, Math.min(software ? 1.5 : 2, Math.sqrt((software ? 640_000 : 4_000_000) / pixels)));
    const resized = size === "mobile" ? css[0] <= 390 && css[1] <= 844
      : size === "large" ? pixels > 4_000_000 : css[0] > 390 && pixels <= 4_000_000;
    return pixels > 0 && resized &&
      css.every((dimension, index) => Math.abs(backing[index] - dimension * ratio) <= 1);
  };
  await expect.poll(() => matchesBudget("desktop")).toBe(true);
  await page.setViewportSize({ width: 3840, height: 2160 });
  await expect.poll(() => matchesBudget("large")).toBe(true);

  // Check the resize itself. A settled screenshot misses a stale 4K canvas
  // clipped to the upper corner of the newly compact battlefield.
  await field.evaluate(root => {
    const element = root.querySelector<HTMLCanvasElement>("[data-field-paint] canvas")!;
    const frames: number[][] = [];
    const observer = new ResizeObserver(() => {
      frames.push([root.clientWidth, root.clientHeight, element.clientWidth, element.clientHeight]);
    });
    observer.observe(root);
    Object.assign(root, { finishResize: () => { observer.disconnect(); return frames; } });
  });
  await page.setViewportSize({ width: 390, height: 844 });
  await expect.poll(() => matchesBudget("mobile")).toBe(true);
  const frames = await field.evaluate(node =>
    (node as HTMLElement & { finishResize(): number[][] }).finishResize());
  expect(frames.some(([w, h]) => w <= 390 && h <= 844)).toBe(true);
  expect(frames.filter(([w, h, cw, ch]) => w !== cw || h !== ch)).toEqual([]);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T19 keeps full card prints available when WebGL reaches the texture budget", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  const art = await page.evaluate(() => {
    const canvas = document.createElement("canvas");
    canvas.width = 2400;
    canvas.height = 3300;
    const paint = canvas.getContext("2d")!;
    paint.fillStyle = "#284f61";
    paint.fillRect(0, 0, canvas.width, canvas.height);
    return canvas.toDataURL("image/webp").split(",")[1];
  });
  await page.route(/\/api\/v1\/cards\/[^/]+\/image\?/, route =>
    route.fulfill({ contentType: "image/webp", body: Buffer.from(art, "base64") }));
  const cards = Array.from({ length: 7 }, (_, index) => ({
    id: `A${index + 1}`, cid: `00000000-0000-4000-8000-${String(index + 1).padStart(12, "0")}`,
    n: `Large print ${index + 1}`, t: "Artifact", o: "Draw a card.",
  }));
  await fixture.publish(null, "active", [], cards);
  const field = page.getByTestId("meridian-field");
  const retry = field.getByRole("button", { name: "Retry 3D board" });
  await expect(retry).toBeVisible();
  await expect(field).toHaveAttribute("data-field-renderer", "dom");
  await expect(field.locator("canvas")).toHaveCount(0);
  const first = field.getByRole("button", { name: "Inspect Large print 1" });
  const image = first.locator("img");
  await expect.poll(() => image.evaluate(node => (node as HTMLImageElement).naturalWidth)).toBe(2400);
  await first.focus();
  await expect(field.getByTestId("own-battlefield")).toHaveAttribute("data-permanent-count", "7");
  await expect(page.locator(".floating-card-preview")).toContainText("Large print 1");
  await expect(page.getByRole("region", { name: "Card viewer", exact: true })).toContainText("Draw a card.");
  await fixture.publish(null, "active", [], cards.slice(0, 1));
  await retry.click();
  await expect(field).toHaveAttribute("data-field-renderer", "webgl");
  await expect(field.locator("canvas")).toHaveAttribute("data-texture-ready", "1");
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T15 displays a drawn hand card while the full print is slow or unavailable", async ({ page }) => {
  await quietTable(page);
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const spare = { id: "A11", n: "Plains", t: "Basic Land" };
  const drawn = { id: "A12", cid: "4b6377da", n: "Danitha Capashen, Paragon", t: "Legendary Creature", m: "{2}{W}" };
  const standard = '<svg xmlns="http://www.w3.org/2000/svg" width="488" height="680"><rect width="488" height="680" fill="teal"/></svg>';
  let release!: () => void;
  const held = new Promise<void>(resolve => { release = resolve; });
  let full = 0;
  await page.route("**/api/v1/cards/4b6377da/image?**", async route => {
    if (new URL(route.request().url()).searchParams.get("preview_width") === "976") {
      full++;
      await held;
      return route.fulfill({ status: 502 });
    }
    return route.fulfill({ contentType: "image/svg+xml", body: standard });
  });
  fixture.setLocalZones({ hand_n: 1, lib_n: 28 });
  await fixture.publish(null, "active", [], [], [], [spare]);
  await expect(page.getByTestId("tabletop-hand")).toBeVisible();
  fixture.setLocalZones({ hand_n: 2, lib_n: 27 });
  fixture.showMotionEvents([{ id: 1, c: "card.draw", a: "A", pub: true,
    motion: { v: 1, kind: "draw", count: 1, ref: drawn.id } }]);
  await fixture.publish(null, "active", [], [], [], [spare, drawn]);
  const card = page.locator('[data-fan-entry="A12"]');
  const image = card.locator("[data-fan-face] img:visible");
  try {
    await expect(card).toHaveAccessibleName(/Danitha Capashen/);
    await expect.poll(() => full).toBeGreaterThan(0);
    await expect(card.locator("[data-fan-face]")).not.toHaveAttribute("data-dealing");
    await expect.poll(() => image.evaluate(node => (node as HTMLImageElement).naturalWidth), { timeout: 4500 }).toBe(488);
    await expect(image).toHaveAttribute("src", /size=normal&face=0&preview=true$/);
  } finally {
    release();
  }
  await fixture.publish(null, "active", [], [], [], [spare, drawn]);
  await expect(image).toBeVisible();
  await expect.poll(() => image.evaluate(node => (node as HTMLImageElement).naturalWidth)).toBe(488);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T15 upgrades a hand preview only while its projected face remains visible", async ({ page }) => {
  await quietTable(page);
  const fixture = await table(page, {}, "A", "/tabletop");
  const cards = [
    { id: "A12", cid: "4b6377da", n: "Danitha Capashen, Paragon", t: "Legendary Creature" },
    { id: "A13", cid: "00000013", n: "Temporary card", t: "Artifact" },
    { id: "A14", cid: "00000014", n: "Unavailable art", t: "Land" },
  ];
  let release!: () => void;
  const held = new Promise<void>(resolve => { release = resolve; });
  const requested = new Set<string>();
  await page.route("**/api/v1/cards/*/image?**", async route => {
    const url = new URL(route.request().url());
    if (url.pathname.includes("00000014")) return route.fulfill({ status: 502 });
    const detail = url.searchParams.get("preview_width") === "976";
    if (detail) {
      requested.add(url.pathname);
      await held;
    }
    return route.fulfill({ contentType: "image/svg+xml",
      body: `<svg xmlns="http://www.w3.org/2000/svg" width="${detail ? 744 : 488}" height="680"><rect width="100%" height="100%" fill="teal"/></svg>` });
  });
  const first = page.locator('[data-fan-entry="A12"] img:visible');
  const second = page.locator('[data-fan-entry="A13"]');
  try {
    await fixture.publish(null, "active", [], [], [], cards);
    await expect.poll(() => requested.size).toBe(2);
    await expect.poll(() => first.evaluate(node => (node as HTMLImageElement).naturalWidth)).toBe(488);
    await fixture.publish(null, "active", [], [], [], [cards[0], { id: "A13", n: "?", fd: true }, cards[2]]);
    await expect(second).toContainText("Face-down card");
  } finally {
    release();
  }
  await expect.poll(() => first.evaluate(node => (node as HTMLImageElement).naturalWidth)).toBe(744);
  await expect(second.locator("img")).toHaveCount(0);
  await expect(second).not.toContainText("Temporary card");
  await expect(page.locator('[data-fan-entry="A14"] strong')).toHaveText("Unavailable art");
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T19 recovers a failed large print on the WebGL and flat boards", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  const card = { id: "A1", cid: "00000001", n: "Recovering print", t: "Artifact", o: "Draw a card." };
  const standard = Buffer.from("UklGRjQAAABXRUJQVlA4ICgAAABwAQCdASoBAAEAAUAmJaACdAGIQAD+9j/YMttoff/JT/7yv9d2zAAA", "base64");
  const requested: string[] = [];
  await page.route("**/api/v1/cards/00000001/image?**", route => {
    const params = new URL(route.request().url()).searchParams;
    const width = params.get("preview_width") ?? "default";
    requested.push(params.get("size") + ":" + width);
    return width === "976" ? route.fulfill({ status: 502 }) : route.fulfill({ contentType: "image/webp", body: standard });
  });
  await fixture.publish(null, "active", [], [card]);
  const field = page.getByTestId("meridian-field");
  const canvas = field.locator("canvas");
  await expect(canvas).toHaveAttribute("data-texture-ready", "1");
  await expect(field).toHaveAttribute("data-field-renderer", "webgl");
  expect(requested[0]).toBe("png:976");
  expect(requested).toContain("normal:default");

  await canvas.evaluate(node => node.dispatchEvent(new Event("webglcontextlost", { cancelable: true })));
  await expect(field.getByRole("button", { name: "Retry 3D board" })).toBeVisible();
  await expect(field).toHaveAttribute("data-field-renderer", "dom");
  const anchor = field.getByRole("button", { name: "Inspect Recovering print" });
  await expect.poll(() => anchor.locator("img").evaluate(node => (node as HTMLImageElement).naturalWidth)).toBe(1);
  await expect(anchor.locator("img")).toHaveAttribute("src", /preview=true$/);
  await anchor.focus();
  const viewer = page.getByRole("region", { name: "Card viewer", exact: true });
  await expect(viewer).toContainText("Draw a card.");
  await viewer.getByLabel("Card viewer contents").selectOption("both");
  await expect(viewer.locator(".inspector-art > img")).toHaveAttribute("src", /size=normal&face=0&preview=true$/);
  await expect(page.getByTestId("hover-card-preview").locator(".inspector-art > img"))
    .toHaveAttribute("src", /size=normal&face=0&preview=true$/);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T19 reuses the battlefield print in both Meridian inspectors", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  const image = Buffer.from("UklGRjQAAABXRUJQVlA4ICgAAABwAQCdASoBAAEAAUAmJaACdAGIQAD+9j/YMttoff/JT/7yv9d2zAAA", "base64");
  await page.route("**/api/v1/cards/00000001/image?**", route =>
    route.fulfill({ contentType: "image/webp", body: image }));
  await fixture.publish(null, "active", [], [
    { id: "A1", cid: "00000001", n: "Field print", t: "Artifact", o: "Draw a card." },
  ]);
  const field = page.getByTestId("meridian-field");
  await field.getByRole("button", { name: "Inspect Field print" }).focus();
  const print = /size=png&face=0&preview=true&preview_width=976$/;
  const viewer = page.getByRole("region", { name: "Card viewer", exact: true });
  await viewer.getByLabel("Card viewer contents").selectOption("both");
  const preview = page.getByTestId("hover-card-preview");
  for (const inspection of [viewer, preview]) {
    const art = inspection.locator(".inspector-art > img");
    await expect(art).toHaveAttribute("src", print);
    await expect.poll(() => art.evaluate(node => (node as HTMLImageElement).naturalWidth)).toBe(1);
  }
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T35 shares current and printed rules, counters, stat sources and an Alt lock across both inspectors", async ({ page }) => {
  test.slow();
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  const webp = "UklGRjQAAABXRUJQVlA4ICgAAABwAQCdASoBAAEAAUAmJaACdAGIQAD+9j/YMttoff/JT/7yv9d2zAAA";
  await page.route(/\/api\/v1\/cards\/[^/]+\/image\?/, route =>
    route.fulfill({ contentType: "image/webp", body: Buffer.from(webp, "base64") }));
  const card = { id: "A1", cid: "00000001", n: "Layered creature", t: "Creature", p: 5, q: 6, ctr: { "+1/+1": 1 },
    display_v1: {
      text_mode: "override", text: "When this attacks, draw a card.",
      keywords: ["Flying", "Vigilance", "Indestructible", "Reach", "Lifelink"],
      stats: { base: ["2", "2"], reasons: [
        { operation: "modify_power_toughness", p: 2, q: 3, source: "Giant Growth", duration: "until_end_of_turn" },
        { operation: "counters", p: 1, q: 1 },
      ] },
    },
  };
  const other = { id: "A2", n: "Other creature", t: "Creature", p: 1, q: 2 };
  fixture.setDefinitions([{ cid: card.cid, n: card.n, t: card.t, o: "This creature can't attack.", p: "2", q: "2" }]);
  await fixture.publish(null, "active", [], [card, other]);
  const field = page.getByTestId("own-battlefield");
  const anchor = field.getByRole("button", { name: /Inspect Layered creature/ });
  await anchor.focus();
  const hover = page.locator(".floating-card-preview[data-full-print]");
  const viewer = page.getByRole("region", { name: "Card viewer", exact: true });
  await viewer.getByLabel("Card viewer contents").selectOption("both");
  for (const inspection of [hover, viewer]) {
    await expect(inspection.getByLabel("Current rules text")).toContainText("When this attacks, draw a card.");
    await expect(inspection.getByText("Current 5/6", { exact: true })).toBeVisible();
    await expect(inspection.locator('[title="Printed 2/2"]')).toBeVisible();
    await expect(inspection.getByText("+2/+3", { exact: true })).toBeVisible();
    const equation = inspection.locator(".card-inspector-condition-summary");
    await expect(equation.locator(".stat-base")).toHaveText("2/2");
    await expect(equation.locator("[data-current-stats]")).toHaveAttribute("data-current-stats", "5/6");
    await expect(equation).toContainText("=");
    await expect(inspection.locator("[data-counter-name='+1/+1']")).toBeVisible();
    await expect(inspection.locator(".inspector-keywords-left [data-ability]")).toHaveCount(3);
    await expect(inspection.locator(".inspector-keywords-right [data-ability]")).toHaveCount(2);
    await expect(inspection.locator("[data-printed-counter='+1/+1']")).toBeVisible();
  }
  await expect(hover.getByText("This creature can't attack.")).toBeVisible();
  await expect(viewer.locator("del").filter({hasText:"This creature can't attack."})).toHaveCSS("text-decoration-color", "rgb(0, 0, 0)");
  await expect(viewer.getByText("This creature can't attack.")).toBeVisible();
  await anchor.focus();
  await page.keyboard.down("Alt");
  await field.getByRole("button", { name: "Inspect Other creature" }).focus();
  await expect(viewer.getByText("Locked", { exact: true })).toBeVisible();
  await expect(viewer.getByText(card.n, { exact: true })).toBeVisible();
  await page.keyboard.up("Alt");
  await expect(viewer.getByText(other.n, { exact: true })).toBeVisible();
  await page.getByTestId("open-game-menu").press("Enter");
  await page.getByRole("button", { name: "Table settings", exact: true }).press("Enter");
  await page.getByTestId("table-settings").locator(":scope > summary").press("Enter");
  const shortcuts = page.getByRole("checkbox", { name: "Global table shortcuts", exact: true });
  await shortcuts.press("Space");
  await expect(shortcuts).not.toBeChecked();
  await page.getByTestId("open-game-menu").press("Enter");
  await anchor.focus();
  await page.keyboard.down("Alt");
  try {
    await field.getByRole("button", { name: "Inspect Other creature" }).focus();
    await expect(viewer.getByText(other.n, { exact: true })).toBeVisible();
    await expect(viewer.getByText("Locked", { exact: true })).toHaveCount(0);
  } finally {
    await page.keyboard.up("Alt");
  }
  await viewer.getByRole("button", { name: "Pin card", exact: true }).press("Enter");
  await expect(viewer.getByRole("button", { name: "Unpin card", exact: true })).toBeVisible();
  await anchor.focus();
  await expect(viewer.getByText(card.n, { exact: true })).toBeVisible();
  await page.getByTestId("meridian-field").focus();
  await expect(viewer.getByText(other.n, { exact: true })).toBeVisible();
  await viewer.getByRole("button", { name: "Unpin card", exact: true }).press("Enter");
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T35 fits a field preview beside its source and outside the viewer and priority dock", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  await page.route(new RegExp("/api/v1/cards/[^/]+/image[?]"), route => route.fulfill({
    contentType: "image/svg+xml",
    body: '<svg xmlns="http://www.w3.org/2000/svg" width="488" height="682"><rect width="100%" height="100%" fill="#35495c"/></svg>',
  }));
  const card = { id: "C7", cid: "00000007", n: "Watch Drake", t: "Creature", p: 2, q: 3, dmg: 1, o: "Flying" };
  fixture.setAdditionalBoards({ C: { life: 40, hand_n: 2, lib_n: 90, in: 1, bf: [card] },
    D: { life: 40, hand_n: 2, lib_n: 90, in: 1 } });
  await fixture.publish({ id: "preview-clearance", kind: "priority", actor: "A", sim: 0, allow: ["pass"],
    cap: "cap:preview-clearance", ctx: {}, legal_actions: [{ id: "pass", action: "pass" }] });
  const anchor = page.getByTestId("battlefield-C").getByRole("button", { name: /Inspect Watch Drake/ });
  const preview = page.getByTestId("hover-card-preview");
  const rail = page.locator("[data-meridian-rail]");
  const viewer = rail.getByRole("region", { name: "Card viewer", exact: true });
  const tray = page.getByTestId("decision-panel");
  const field = page.getByTestId("meridian-field");
  await anchor.focus();
  await expect(viewer.getByText("1 damage marked", { exact: true })).toBeVisible();
  for (const [width, height] of [[1366, 768], [1920, 1080], [1366, 650]]) {
    await page.setViewportSize({ width, height });
    await expect(preview.getByText("1 damage marked", { exact: true })).toBeVisible();
    await expect.poll(async () => {
      const [box, source, dock, decision, playArea] = await Promise.all(
        [preview, anchor, rail, tray, field].map(node => node.boundingBox()));
      if (!box || !source || !dock || !decision || !playArea) return false;
      const overlaps = (other: typeof box) => box.x < other!.x + other!.width - 1
        && box.x + box.width > other!.x + 1 && box.y < other!.y + other!.height - 1
        && box.y + box.height > other!.y + 1;
      return box.width >= 260 && box.height > 0 && box.x >= playArea.x
        && box.y >= playArea.y && box.y + box.height <= height - 10
        && ![source, dock, decision].some(overlaps);
    }).toBe(true);
  }
  await captureChoiceDock(page, "meridian-field-inspection-clear-of-dock");
  await field.focus();
  await expect(preview).toHaveCount(0);
  await expect(viewer.getByText("1 damage marked", { exact: true })).toBeVisible();
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T35 Escape dismisses a preview and restores the pinned viewer without moving focus", async ({ page }) => {
  await quietTable(page);
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const cards = [
    { id: "A2", n: "Pinned Drake", t: "Creature", p: 2, q: 3, o: "Flying" },
    { id: "A3", n: "Second Drake", t: "Creature", p: 2, q: 4, o: "Vigilance" },
  ];
  await fixture.publish(null, "active", [], cards);
  const field = page.getByTestId("meridian-field");
  const first = field.getByRole("button", { name: /^Inspect Pinned Drake/ });
  const second = field.getByRole("button", { name: /^Inspect Second Drake/ });
  const viewer = page.getByRole("region", { name: "Card viewer", exact: true });
  const preview = page.getByTestId("hover-card-preview");

  await first.focus();
  await expect(preview).toContainText("Pinned Drake");
  await viewer.getByRole("button", { name: "Pin card", exact: true }).click();
  await field.focus();
  await expect(preview).toHaveCount(0);
  await expect(viewer).toContainText("Pinned Drake");

  await second.focus();
  await expect(preview).toContainText("Second Drake");
  await expect(viewer).toContainText("Second Drake");
  await page.keyboard.press("Escape");
  await expect(preview).toHaveCount(0);
  await expect(second).toBeFocused();
  await expect(viewer).toContainText("Pinned Drake");
  await expect(viewer.getByRole("button", { name: "Unpin card", exact: true })).toBeVisible();

  await field.focus();
  await second.focus();
  await expect(preview).toContainText("Second Drake");
  await page.keyboard.down("Alt");
  try {
    await field.focus();
    await expect(preview).toContainText("Second Drake");
    await expect(page.locator(".floating-card-preview[data-interactive]")).toBeVisible();
    await expect(viewer).toContainText("Second Drake");
  } finally {
    await page.keyboard.up("Alt");
  }
  await expect(viewer).toContainText("Pinned Drake");
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T35 dismisses a stack preview when its source scrolls out", async ({ page }) => {
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const source = { id: "A4", n: "Trace origin", t: "Artifact", o: "Tap: Add one mana." };
  const targets = Array.from({ length: 30 }, (_, index) => ({
    id: "C" + (index + 1), n: "Long named target " + (index + 1), t: "Creature",
  }));
  fixture.setAdditionalBoards({ C: { in: 1, life: 40, lib_n: 90, hand_n: 0, bf: targets } });
  await fixture.publish(null, "active", [{
    id: "S1", n: "Many targets", label: "Many targets", ctl: "A", kind: "activated_ability",
    targets: targets.map(card => card.id), trace: { source: { ref: source.id, label: source.n }, origin: "battlefield" },
  }], [source]);

  await page.locator('[data-stack-ref="S1"]').getByRole("button", { name: /^Trace / }).click();
  const trace = page.getByTestId("stack-trace");
  const mention = trace.locator(".table-card-mention").filter({ hasText: source.n });
  const preview = page.getByTestId("hover-card-preview");
  await mention.focus();
  await expect(preview).toContainText(source.n);
  expect(await trace.evaluate(node => node.scrollHeight > node.clientHeight)).toBe(true);
  await trace.evaluate(node => { node.scrollTop = node.scrollHeight; });
  await expect(preview).toHaveCount(0);
  await expect(mention).toBeFocused();
  await expect(trace).toBeVisible();
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T35 shows projected keywords around the card and above its Oracle text", async ({ page }) => {
  const fixture = await table(page, {}, "A", "/tabletop");
  const card = { id: "A3", n: "Watchful Sliver", t: "Creature", p: 2, q: 2,
    o: "Vigilance\nWhenever this attacks, you gain 1 life." };
  const granted = ["Vigilance", "Flying", "Trample", "Haste", "Reach", "Menace", "Lifelink"];
  await fixture.publish(null, "active", [], [{ ...card, k: granted }]);
  const anchor = page.getByTestId("own-battlefield").locator('[data-scene-key="A3"]');
  await expect(anchor.locator("[data-ability]")).toHaveCount(7);
  await expect(anchor.locator("[data-ability='flying']")).toBeVisible();
  await expect(anchor).toHaveAccessibleName(/Trample/);
  await anchor.focus();
  const preview = page.locator(".floating-card-preview[data-full-print]");
  await expect(preview.getByText("Card art unavailable")).toBeVisible();
  await expect(preview.getByText("Whenever this attacks, you gain 1 life.")).toBeVisible();
  const viewer = page.getByRole("region", { name: "Card viewer", exact: true });
  const keywords = viewer.getByLabel("Current abilities");
  await expect(keywords).toContainText("Trample");
  const contents = viewer.getByRole("combobox", { name: "Card viewer contents" });
  await contents.selectOption("card");
  await expect(viewer.getByText("Whenever this attacks, you gain 1 life.")).toBeVisible();
  await contents.selectOption("both");
  const labels = await viewer.locator("[aria-label='Current abilities'], [aria-label='Oracle text']").evaluateAll(
    nodes => nodes.map(node => node.getAttribute("aria-label")));
  expect(labels).toEqual(["Oracle text", "Current abilities"]);
  await fixture.publish(null, "active", [], [{ ...card, k: ["Vigilance"] }]);
  await expect(anchor.locator("[data-ability]")).toHaveCount(1);
  await expect(keywords).not.toContainText("Trample");
  await viewer.getByRole("region", { name: "Card details" }).focus();
  await expect(preview).toHaveCount(0);
  await expect(viewer).toContainText("Whenever this attacks, you gain 1 life.");
  await fixture.publish(null, "active", [], [{ id: card.id, n: "?", fd: 1 }]);
  await expect(viewer).not.toContainText("Watchful Sliver");
  await expect(viewer).not.toContainText("Whenever this attacks, you gain 1 life.");
});

for (const keyboard of [false, true]) test(keyboard
  ? "@browser-lifecycle @T24 orders triggers and declares combat without a pointer"
  : "@browser-rules @T33 stages attacks and blocks directly on the Meridian canvas", async ({ page }) => {
  test.slow();
  await quietTable(page);
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const yours = { id: "A9", n: "Your creature", t: "Creature", p: 2, q: 2 };
  const theirs = { id: "B9", n: "Opposing creature", t: "Creature", p: 3, q: 3 };
  const scene = page.getByTestId("meridian-field");
  const panel = page.getByTestId("decision-panel");
  const arrows = page.locator("canvas[data-attack-arrow-count]");
  const activate = (control: ReturnType<typeof panel.getByTestId>) => keyboard ? control.press("Enter") : control.click();
  const clickCard = async (ref: string) => {
    await expect(scene.locator("canvas")).toBeVisible();
    const card = scene.locator(`[data-card-ref="${ref}"]`);
    await expect(card).toBeVisible();
    if (keyboard) { await activate(card); return; }
    // The projected anchors update after the dock's viewport checks.
    await expect.poll(() => card.evaluate(node => {
      const rect = node.getBoundingClientRect();
      return document.elementFromPoint(rect.x + rect.width / 2, rect.y + rect.height / 2)?.tagName;
    })).toBe("CANVAS");
    const bounds = (await card.boundingBox())!;
    const x = bounds.x + bounds.width / 2;
    const y = bounds.y + bounds.height / 2;
    await page.mouse.click(x, y);
  };
  const assign = (id: string, action: "attack" | "block", source: string, target: string): Decision => ({
    id, kind: action === "attack" ? "combat.attackers" : "combat.blockers", actor: "A", sim: 0, allow: [action], cap: `cap:${id}`,
    ctx: action === "attack" ? { allows_empty_attack: true } : { attackers: [target] },
    legal_actions: [{ id: action, action, form: { v: 1,
      fields: [{ name: action === "attack" ? "attackers" : "blocks", label: "Combat assignment", control: "assignment_map",
        required: true, allow_none: true, rows: [{ value: source, options: [{ value: target, label: target }] }] }],
      submit_label: "Confirm" } }],
  });

  if (keyboard) {
    const triggers = [{ id: "S1", label: "First trigger" }, { id: "S2", label: "Second trigger" }];
    await fixture.publish({
      id: "keyboard-order", kind: "trigger.order", actor: "A", sim: 0, cap: "cap:keyboard-order", allow: ["order"],
      ctx: { triggers },
      legal_actions: [{ id: "order", action: "order", form: {
        v: 1, submit_label: "Confirm order", fields: [{ name: "triggers", control: "refs", required: true,
          ordered: true, minimum: 2, maximum: 2, options: triggers.map(({ id, label }) => ({ value: id, label })) }],
      } }],
    });
    await panel.getByRole("button", { name: "Move trigger 2 earlier in resolution" }).press("Enter");
    expect(fixture.commands).toHaveLength(0);
    await panel.getByTestId("submit-choice").press("Enter");
    await expect.poll(() => fixture.commands.at(-1)?.choices).toEqual({ triggers: ["S2", "S1"] });
  }
  let previous = fixture.commands.length;
  fixture.showTurn("A", "combat", "declare_attackers");
  await fixture.publish(assign("field-attack", "attack", yours.id, "B"), "active", [], [yours], [theirs]);
  await expect(page.getByTestId("adaptive-decision")).toHaveAttribute("data-decision-presentation", "inline");
  const checkCombatDock = async (step: string) => {
    await expect(scene.locator("canvas").first()).toBeVisible();
    await expect(page.getByTestId("phase-rail").getByText(step, { exact: true })).toBeVisible();
    for (const width of [1366, 2560, 3840]) {
      await page.setViewportSize({width, height: Math.floor(width * 9 / 16)});
      await expect.poll(() => panel.evaluate(root => {
        const dock = root.closest(".table-bottom-dock")!;
        const controls = [...root.querySelectorAll("[data-meridian-attack-actions] button, [data-meridian-block-controls] button")]
          .map(b => b.getBoundingClientRect()).filter(r => r.height);
        return controls.length > 0 && controls.every(rect => rect.top >= dock.getBoundingClientRect().top - 1 && rect.bottom <= innerHeight + 1)
          && [dock, root, root.closest(".decision-dock")!].every(el => {
            const overflow = getComputedStyle(el).overflowY;
            return overflow === "visible" || el.scrollHeight <= el.clientHeight + 1;
          });
      }), {timeout: 45000}).toBe(true);
    }
    await page.setViewportSize({width:1366, height:768});
  };
  if (!keyboard) await checkCombatDock("Declare Attackers");
  const attackControls = panel.getByRole("group", { name: "Attack actions" });
  const all = attackControls.getByRole("button", { name: "Attack All", exact: true });
  const none = attackControls.getByRole("button", { name: "No Attacks", exact: true });
  const confirmAttack = attackControls.getByTestId("submit-choice");
  await expect(attackControls.getByRole("button")).toHaveCount(3);
  const [allBounds, noneBounds, confirmBounds] = await Promise.all([all.boundingBox(), none.boundingBox(), confirmAttack.boundingBox()]);
  expect(allBounds!.y).toBe(noneBounds!.y);
  expect(allBounds!.y + allBounds!.height).toBeLessThanOrEqual(confirmBounds!.y);
  expect(confirmBounds!.x).toBe(allBounds!.x);
  expect(confirmBounds!.x + confirmBounds!.width).toBe(noneBounds!.x + noneBounds!.width);
  await activate(all);
  // One legal defender is preselected. The player still owns the declaration.
  await expect(confirmAttack).toBeEnabled();
  await expect(confirmAttack).toHaveText("Confirm 1 attacker");
  await expect(arrows).toHaveAttribute("data-attack-arrow-count", "1");
  expect(fixture.commands).toHaveLength(previous);
  await activate(none);
  previous++;
  await expect.poll(() => fixture.commands.length).toBe(previous);
  expect(fixture.commands.at(-1)?.choices).toEqual({ attackers: {} });
  await fixture.publish(assign("second-attack", "attack", yours.id, "B"), "active", [], [yours], [theirs]);
  await expect(confirmAttack).toHaveText("Confirm attackers");
  await expect(confirmAttack).toBeDisabled();
  await clickCard(yours.id);
  if (!keyboard) await page.mouse.move(420, 320);
  await expect(arrows).toHaveAttribute("data-attack-arrow-count", "1");
  expect(fixture.commands).toHaveLength(previous);
  await expect(confirmAttack).toHaveText("Confirm 1 attacker");
  await expect(confirmAttack).toBeEnabled();
  await activate(confirmAttack);
  await expect.poll(() => fixture.commands.at(-1)?.choices).toEqual({ attackers: { [yours.id]: "B" } });

  fixture.showTurn("B", "combat", "declare_blockers");
  fixture.showCombat({ atk: { [theirs.id]: "A" }, blk: {} });
  await fixture.publish(assign("field-block", "block", yours.id, theirs.id), "active", [], [yours], [theirs]);
  await expect(page.getByTestId("adaptive-decision")).toHaveAttribute("data-decision-presentation", "inline");
  await expect(panel.getByRole("button", { name: "Confirm blockers", exact: true })).toBeVisible();
  if (!keyboard) await checkCombatDock("Declare Blockers");
  await expect(panel.getByRole("button")).toHaveCount(1);
  await expect(arrows).toHaveAttribute("data-attack-arrow-count", "1");
  await clickCard(yours.id);
  await expect(scene.locator(`[data-card-ref="${theirs.id}"]`)).toHaveAttribute("data-combat-choice", "available");
  if (!keyboard) {
    await page.mouse.move(630, 365);
    await expect(arrows).toHaveAttribute("data-block-arrow-count", "1");
  }
  await clickCard(theirs.id);
  await expect(arrows).toHaveAttribute("data-attack-arrow-count", "0");
  await expect(arrows).toHaveAttribute("data-block-arrow-count", "1");
  await expect(page.locator(".floating-card-preview")).toHaveCount(0);
  expect(fixture.commands).toHaveLength(previous + 1);
  await activate(panel.getByRole("button", { name: "Confirm blockers", exact: true }));
  await expect.poll(() => fixture.commands.at(-1)?.choices).toEqual({ blocks: { [yours.id]: theirs.id } });
});

test("@browser-rules @T33 clears staged attackers and their payment after an accepted rewind", async ({ page }) => {
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const creature = { id: "A31", n: "Traveling Drake", t: "Creature", p: 2, q: 2 };
  const annex = { id: "B19", n: "Norn's Annex", t: "Artifact" };
  const cost = { id: "annex-cost", kind: "phyrexian", variable: creature.id, option: "B",
    source: annex.id, label: "Norn's Annex", mana: { W: 1 }, life: 2, methods: ["mana", "life"] };
  const decision: Decision = { id: "attack-before-and-after-rewind", kind: "combat.attackers", actor: "A", sim: 0,
    allow: ["attack"], cap: "cap:before", ctx: { allows_empty_attack: true, declaration_costs: [cost] },
    legal_actions: [{ id: "attack", action: "attack", form: { v: 1, fields: [
      { name: "attackers", label: "Attackers and defenders", control: "assignment_map", required: true, allow_none: true,
        rows: [{ value: creature.id, options: [{ value: "B", label: "Seat B" }] }] },
      { name: "phyrexian_payments", label: "Payment for selected Phyrexian attack costs", control: "assignment_map", required: false,
        allow_none: true, rows: [{ value: cost.id, label: "Norn's Annex. Defender: B.", options: [
          { value: "mana", label: "Pay {W}" }, { value: "life", label: "Pay 2 life" },
        ] }] },
    ] } }] };
  fixture.showTurn("A", "combat", "declare_attackers");
  await fixture.publish(decision, "active", [], [creature], [annex]);
  const card = page.getByTestId("meridian-field").getByRole("button", { name: /^Inspect Traveling Drake/ });
  const form = page.getByRole("form", { name: "Declare attackers", exact: true });
  const confirm = form.getByTestId("submit-choice");
  const payment = form.getByRole("combobox", { name: /Norn's Annex/ });
  await card.press("Enter");
  await expect(confirm).toHaveText("Confirm 1 attacker");
  await expect(payment).toHaveValue("");
  await payment.selectOption("life");
  expect(fixture.commands).toHaveLength(0);

  await fixture.publish(decision, "paused", [], [creature], [annex]);
  await fixture.publish(decision, "active", [], [creature], [annex]);
  await expect(payment).toHaveValue("life");
  const proposal: RewindProposalState = {
    id: "rewound-attack", status: "complete", timeline_id: "new-combat-timeline", from_revision: 3, from_turn: 1, proposer: "B",
    target: { command: 1, revision: 1, turn: 1, seat: "A", active_seat: "A", phase: "combat",
      step: "declare_attackers", decision: "combat.attackers", action: "attack", resolved: [] },
    voters: [{ name: "Fixture player", seat: "A" }, { name: "Other player", seat: "B" }], votes: { A: true, B: true },
  };
  fixture.restoreRewind(proposal);
  await fixture.publish({ ...decision, cap: "cap:after" }, "active", [], [creature], [annex]);

  await expect(confirm).toHaveText("Confirm attackers");
  await expect(payment).toHaveCount(0);
  expect(fixture.commands).toHaveLength(0);
  await card.press("Enter");
  await expect(payment).toHaveValue("");
  await confirm.press("Enter");
  await expect(form.getByRole("alert")).toContainText("Choose mana or life");
  expect(fixture.commands).toHaveLength(0);

  await payment.selectOption("life");
  await expect(form.getByRole("alert")).toHaveCount(0);
  await confirm.press("Enter");
  await expect.poll(() => fixture.commands.map(command => [command.capability, command.choices]))
    .toEqual([["cap:after", { attackers: { A31: "B" }, phyrexian_payments: { "annex-cost": "life" } }]]);
});


test("@browser-lifecycle @T19 keeps a failed card print readable without leaving the 3D board", async ({ page }, info) => {
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const failed: string[] = [];
  await page.route("**/api/v1/cards/00000017/image?**", route => {
    failed.push(new URL(route.request().url()).searchParams.get("size") ?? "");
    return route.fulfill({ status: 404 });
  });
  await page.route(/\/api\/v1\/cards\/(?:00000018|00000019)\/image\?/, route => route.fulfill({
    contentType: "image/svg+xml",
    body: '<svg xmlns="http://www.w3.org/2000/svg" width="488" height="680"><rect width="488" height="680" fill="#225878"/></svg>',
  }));
  const swamp = { id: "A17", n: "Swamp", cid: "00000017", t: "Basic Land — Swamp", tap: 1 };
  const island = { id: "A18", n: "Island", cid: "00000018", t: "Basic Land — Island" };
  const unknown = { id: "A20", n: "?", fd: true, t: "Creature" };
  const newLand = { id: "A19", n: "Mountain", cid: "00000019", t: "Basic Land — Mountain" };
  await fixture.publish(null, "active", [], [swamp, island, unknown]);

  const field = page.getByTestId("meridian-field");
  await expect(field).toHaveAttribute("data-field-renderer", "webgl");
  const tile = field.getByRole("button", { name: "Inspect Swamp, tapped", exact: true });
  await expect(tile.getByText("Swamp", { exact: true })).toBeVisible();
  await expect(field.getByRole("button", { name: "Inspect Island", exact: true }).getByText("Island", { exact: true })).toHaveCount(0);
  await expect(field.getByRole("button", { name: "Inspect Face-down card", exact: true })
    .getByText("Face-down card", { exact: true })).toHaveCount(0);
  await expect.poll(() => [...new Set(failed)].sort()).toEqual(["normal", "png"]);
  const count = failed.length;
  await fixture.publish(null, "active", [], [swamp, island, unknown, newLand]);
  await expect(field.getByRole("button", { name: "Inspect Mountain", exact: true })).toBeVisible();
  await expect(tile.getByText("Swamp", { exact: true })).toBeVisible();
  expect(failed).toHaveLength(count);

  const evidence = process.env.MTG_TABLETOP_EVIDENCE_DIR;
  if (evidence) await field.screenshot({ path: evidence + "/" + info.project.name + "-scene-art-fallback.png", animations: "disabled" });

  await fixture.publish(null, "active", [], [{ ...swamp, cid: "00000018" }, unknown]);
  await expect(field).toHaveAttribute("data-field-renderer", "webgl");
  await expect(tile.getByText("Swamp", { exact: true })).toHaveCount(0);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T20 keeps visible cards readable on the flat board when card art fails", async ({ page }) => {
  await page.addInitScript((id) => localStorage.setItem("np:tabletop:v1:" + id, JSON.stringify({ scene: false })), guestId);
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const broken: string[] = [];
  await page.route("**/api/v1/cards/00000017/image?**", route => {
    const url = new URL(route.request().url());
    broken.push(url.searchParams.get("size") ?? "");
    return route.fulfill({ status: 404 });
  });
  await page.route("**/api/v1/cards/00000018/image?**", route => route.fulfill({
    contentType: "image/svg+xml",
    body: '<svg xmlns="http://www.w3.org/2000/svg" width="488" height="680"><rect width="488" height="680" fill="#153c65"/></svg>',
  }));
  const land = { id: "A17", n: "Swamp", cid: "00000017", t: "Basic Land — Swamp", tap: 1 };
  const mountain = { ...land, id: "A21", n: "Mountain", t: "Basic Land — Mountain" };
  const commander = { id: "A18", n: "Yargle and Multani", cid: "00000017", t: "Legendary Creature" };
  const partner = { id: "A19", n: "A second commander", cid: "00000018", t: "Legendary Creature" };
  const hidden = { id: "A20", n: "?", fd: true, t: "Creature" };
  fixture.setLocalZones({ cmd: [commander, partner] });
  await fixture.publish(null, "active", [], [land, mountain, hidden]);

  const field = page.getByTestId("meridian-field");
  await expect(field).toHaveAttribute("data-field-renderer", "dom");
  const tile = field.getByRole("button", { name: "Inspect Swamp, tapped", exact: true });
  for (const name of ["Swamp", "Mountain"]) {
    const landTile = field.getByRole("button", { name: "Inspect " + name + ", tapped", exact: true });
    const fallbackLabel = landTile.getByText(name, { exact: true });
    await expect(fallbackLabel).toBeVisible();
    await expect.poll(() => fallbackLabel.evaluate(node => {
      const ink = node.ownerDocument.createRange();
      ink.selectNodeContents(node);
      return ink.getClientRects().length;
    })).toBe(1);
  }
  await expect(tile.locator("img")).toHaveCount(0);
  await expect.poll(() => [...new Set(broken)].sort()).toEqual(["normal", "png"]);

  const well = field.getByTestId("zone-A-command");
  await expect(well.getByText("Yargle and Multani", { exact: true })).toBeVisible();
  await expect(well.locator("img")).toHaveCount(1);
  await expect(well.getByText("A second commander", { exact: true })).toHaveCount(0);
  const faceDown = field.getByRole("button", { name: "Inspect Face-down card", exact: true });
  await expect(faceDown.locator("img")).toBeVisible();
  await expect(faceDown.getByText("Face-down card", { exact: true })).toHaveCount(0);

  await fixture.publish(null, "active", [], [{ ...land, cid: "00000018" }, mountain, hidden]);
  await expect.poll(() => tile.locator("img").evaluate((image: HTMLImageElement) => image.naturalWidth)).toBe(488);
  await expect(tile.getByText("Swamp", { exact: true })).toHaveCount(0);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-rules @T33 damage names highlight individual identical blockers and the source", async ({ page }) => {
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  fixture.showTurn("A", "combat", "combat_damage");
  const source = { id: "A1", n: "Pitiless Plunderer", t: "Creature", p: 1, q: 4 };
  const sharks = ["B1", "B2"].map(id => ({id, n: "Shark Token", tok: 1, t: "Creature", p: 1, q: 1}));
  await fixture.publish({
    id: "sharks", kind: "combat.damage", actor: "A", sim: 0, allow: ["assign_damage"], cap: "damage", ctx: {},
    legal_actions: [{ id: "assign_damage", action: "assign_damage", form: { v: 1, submit_label: "Assign damage",
      fields: [{ name: "assignments", label: "Combat damage", control: "damage_assignments", required: true,
        default: [{ source: "A1", target: "B1", amount: 1 }],
        combat: { damage_sources: { A1: { power: 1, targets: ["B1","B2"] } } } }] } }],
  }, "active", [], [source], sharks);
  const damage = page.locator(".damage-assignments:visible");
  const highlighted = page.getByTestId("meridian-field").locator("[data-choice-highlight]");
  for (const id of ["B1", "B2", "A1"]) {
    await damage.locator('[data-damage-ref="' + id + '"]').hover();
    await expect(highlighted).toHaveAttribute("data-scene-key", id);
  }
  await damage.getByRole("status").hover();
  await expect(highlighted).toHaveCount(0);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-rules @T33 only prompts for editable combat damage and retains forced rows", async ({ page }) => {
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  fixture.showTurn("A", "combat", "combat_damage");
  const dealer = { id: "A1", n: "Adder", t: "Creature", p: 5, q: 5 };
  const ally = { id: "A2", n: "Owl", t: "Creature", p: 2, q: 2 };
  const wall = { id: "B1", n: "Wall", t: "Creature", p: 1, q: 4 };
  const suggested = [
    { source: "A1", target: "B1", amount: 1 }, { source: "A1", target: "B", amount: 4 },
    { source: "A2", target: "B", amount: 2 },
  ];
  const publish = (id: string, fixed: boolean) => fixture.publish({
    id, kind: "combat.damage", actor: "A", sim: 0, allow: ["assign_damage"], cap: "cap:" + id, ctx: {},
    legal_actions: [{ id: "assign_damage", action: "assign_damage", form: { v: 1, submit_label: "Assign damage",
      fields: [{ name: "assignments", label: "Combat damage", control: "damage_assignments", required: true,
        fixed_damage: fixed, default: suggested, combat: { fixed_sources: ["A2"], damage_sources: {
          A1: { power: 5, targets: ["B1", "B"] }, A2: { power: 2, targets: ["B"] },
          A3: { power: 0, targets: ["B1", "B"] }, A4: { power: 2, targets: [] },
        } } }] } }],
  }, "active", [], [dealer, ally], [wall]);
  await publish("optional-split", false);
  const damage = page.locator(".damage-assignments:visible");
  const inputs = damage.getByRole("spinbutton");
  await expect(inputs).toHaveCount(2);
  await expect(inputs.first()).toHaveValue("1");
  await expect(inputs.last()).toHaveValue("4");
  await expect(damage).not.toContainText("Owl");
  expect(fixture.commands).toHaveLength(0);
  await inputs.last().fill("3");
  await inputs.first().fill("2");
  await page.getByTestId("submit-choice").filter({ visible: true }).click();
  await expect.poll(() => fixture.commands[0]?.choices).toEqual({ assignments: expect.arrayContaining([
    { source: "A1", target: "B1", amount: 2 }, { source: "A1", target: "B", amount: 3 }, suggested[2],
  ]) });
  await publish("guided-split", true);
  await expect.poll(() => fixture.commands[1]?.choices).toEqual({ assignments: suggested });
  await expect(damage).toHaveCount(0);
  const automatic = [{ source: "A1", target: "B1", amount: 5 }];
  await fixture.publish({
    id: "no-excess", kind: "combat.damage", actor: "A", sim: 0, allow: ["assign_damage"], cap: "cap:no-excess", ctx: {},
    legal_actions: [{ id: "assign_damage", action: "assign_damage", form: { v: 1, submit_label: "Assign damage",
      fields: [{ name: "assignments", label: "Combat damage", control: "damage_assignments", required: true,
        default: automatic, combat: { fixed_sources: ["A1"], damage_sources: {
          A1: { power: 5, targets: ["B1", "B"] },
        } } }] } }],
  }, "active", [], [dealer], [{ ...wall, q: 5 }]);
  await expect.poll(() => fixture.commands[2]?.choices).toEqual({ assignments: automatic });
  await expect(damage).toHaveCount(0);
  expect(fixture.commands).toHaveLength(3);
});

for (const renderer of ["dom", "webgl"]) test(`@browser-rules @T33 drags combat assignments and preserves attack groups on ${renderer}`, async ({ page }) => {
  if (renderer === "webgl") {
    test.slow();
    await quietTable(page);
  }
  await page.setViewportSize({ width: 1366, height: 768 });
  if (renderer === "dom") await page.addInitScript(id =>
    localStorage.setItem("np:tabletop:v1:" + id, JSON.stringify({ scene: false })), guestId);
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const field = page.getByTestId("meridian-field");
  const creatures = ["Drake", "Roc", "Falcon", "Owl"].map((n, i) => ({ id: "A3" + i, n, t: "Creature", p: 2, q: 2 }));
  const enemy = { id: "B9", n: "Wolf", t: "Creature", p: 3, q: 3 };
  fixture.setAdditionalBoards({ C: { life: 40, hand_n: 0, lib_n: 90, in: 1 } });
  fixture.showTurn("A", "combat", "declare_attackers");
  await fixture.publish({
    id: "group-attack", kind: "combat.attackers", actor: "A", sim: 0, allow: ["attack"],
    cap: "cap:group-attack", ctx: { allows_empty_attack: true },
    legal_actions: [{ id: "attack", action: "attack", form: { v: 1, submit_label: "Confirm",
      fields: [{ name: "attackers", label: "Combat assignment", control: "assignment_map", required: true,
        allow_none: true, rows: creatures.map(({ id }) => ({ value: id, options: [{ value: "B" }, { value: "C" }] })) }] } }],
  }, "active", [], creatures, [enemy]);
  await expect(field).toHaveAttribute("data-field-renderer", renderer);
  const card = (ref: string) => field.locator(`[data-scene-key][data-card-ref="${ref}"]`);
  const seat = (ref: string) => field.locator(`[data-seat-target="${ref}"]`);
  async function center(node: ReturnType<typeof card>) {
    await expect(node).toBeVisible();
    const rect = (await node.boundingBox())!;
    return [rect.x + rect.width / 2, rect.y + rect.height / 2] as const;
  }
  async function drag(source: string, target: ReturnType<typeof card>) {
    await page.mouse.move(...await center(card(source)));
    await page.mouse.down();
    const [x, y] = await center(target);
    await page.mouse.move(x, y, { steps: 6 });
    await page.mouse.up();
  }
  const confirm = page.getByTestId("decision-panel").getByTestId("submit-choice").filter({ visible: true });
  await drag("A30", seat("A"));
  await expect(confirm).toHaveText("Confirm attackers");
  await drag("A30", seat("B"));
  await expect(confirm).toHaveText("Confirm 1 attacker");
  await expect(confirm).toBeEnabled();
  await page.mouse.click(...await center(card("A30")));
  await expect(confirm).toHaveText("Confirm attackers");
  for (const [first, second, target] of [["A30", "A31", "B"], ["A32", "A33", "C"]]) {
    await page.mouse.click(...await center(card(first)));
    await page.mouse.click(...await center(card(second)));
    await expect(confirm).toBeDisabled();
    if (target === "B") await seat(target).click();
    else await drag(second, seat(target));
    await expect(confirm).toBeEnabled();
  }
  await expect(confirm).toHaveText("Confirm 4 attackers");
  expect(fixture.commands).toHaveLength(0);
  await confirm.click();
  await expect.poll(() => fixture.commands[0]?.choices).toEqual({ attackers: { A30: "B", A31: "B", A32: "C", A33: "C" } });

  fixture.showTurn("B", "combat", "declare_blockers");
  fixture.showCombat({ atk: { B9: "A" }, blk: {} });
  await fixture.publish({
    id: "drag-block", kind: "combat.blockers", actor: "A", sim: 0, allow: ["block"], cap: "cap:drag-block",
    ctx: { attackers: ["B9"] }, legal_actions: [{ id: "block", action: "block", form: { v: 1, submit_label: "Confirm",
      fields: [{ name: "blocks", label: "Combat assignment", control: "assignment_map", required: true,
        allow_none: true, rows: [{ value: "A30", options: [{ value: "B9" }] }] }] } }],
  }, "active", [], creatures, [enemy]);
  await expect(confirm).toHaveText("Confirm blockers");
  await drag("A30", card("B9"));
  await expect(confirm).toHaveAccessibleDescription("Drake blocks Wolf.");
  expect(fixture.commands).toHaveLength(1);
  await confirm.click();
  await expect.poll(() => fixture.commands[1]?.choices).toEqual({ blocks: { A30: "B9" } });
});

test("@browser-rules @T33 reviews a split attack without dropping restricted attackers", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const flyers = [
    { id: "A31", n: "Traveling Drake", t: "Creature", p: 2, q: 2 },
    { id: "A32", n: "Restless Roc", t: "Creature", p: 2, q: 2 },
    { id: "A33", n: "Tapped Falcon", t: "Creature", p: 2, q: 2, tap: 1 },
  ];
  fixture.setAdditionalBoards({ D: { life: 40, hand_n: 0, lib_n: 90, in: 1 } });
  fixture.showTurn("A", "combat", "declare_attackers");
  await fixture.publish({
    id: "review-split-attack", kind: "combat.attackers", actor: "A", sim: 0, allow: ["attack"],
    cap: "cap:review-split-attack", ctx: { allows_empty_attack: false },
    legal_actions: [{ id: "attack", action: "attack", form: { v: 1, submit_label: "Confirm",
      fields: [{ name: "attackers", label: "Combat assignment", control: "assignment_map", required: true,
        allow_none: false, rows: [
          { value: flyers[0].id, options: [{ value: "B", label: "Seat B" }, { value: "C", label: "Seat C" }] },
          { value: flyers[1].id, options: [{ value: "D", label: "Seat D" }, { value: "C", label: "Seat C" }] },
        ] }] } }],
  }, "active", [], flyers, []);

  const actions = page.getByRole("group", { name: "Attack actions" });
  const confirm = actions.getByTestId("submit-choice");
  const form = page.getByRole("form", { name: "Declare attackers" });
  const defenders = page.getByTestId("meridian-field");
  await expect(actions.getByRole("button", { name: "No Attacks", exact: true })).toBeDisabled();
  await actions.getByRole("button", { name: "Attack All", exact: true }).press("Enter");
  await expect(form.getByRole("status")).toHaveText("Choose a defender for Traveling Drake and Restless Roc.");
  await expect(confirm).toBeDisabled();
  await defenders.locator('[data-seat-target="B"]').press("Enter");
  await expect(form.getByRole("status")).toHaveText("Choose a defender for Restless Roc.");
  await expect(confirm).toBeDisabled();
  expect(fixture.commands).toHaveLength(0);

  await defenders.locator('[data-seat-target="D"]').press("Enter");
  await expect(form.getByRole("status")).toHaveText("Seat B (1) · Seat D (1)");
  await expect(confirm).toHaveText("Confirm 2 attackers");
  await captureChoiceDock(page, "meridian-split-attack-review");
  expect(fixture.commands).toHaveLength(0);
  await confirm.press("Enter");
  await expect.poll(() => fixture.commands.length).toBe(1);
  expect(fixture.commands[0].choices).toEqual({ attackers: { A31: "B", A32: "D" } });
});

test("@browser-lifecycle @T35 keeps a popped-out viewer available while the stack occupies the dock", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  const hand = [{ id: "A3", n: "Inspectable card", t: "Instant" }];
  const publicSpell = [{ id: "S1", n: "Spell on the stack", kind: "spell", ctl: "B" }];
  await fixture.publish(null, "active", [], [], undefined, hand);
  const dock = page.getByRole("complementary", { name: "Card viewer, stack and activity" });
  const viewer = dock.getByRole("region", { name: "Card viewer", exact: true });
  const open = viewer.getByRole("button", { name: "Open in window" });

  const oldOpen = await page.evaluateHandle(() => window.open);
  await page.evaluate(() => { window.open = () => null; });
  await open.click();
  await expect(viewer).toBeVisible();
  await page.evaluate(method => { window.open = method; }, oldOpen);
  await oldOpen.dispose();

  const opening = page.waitForEvent("popup");
  await open.click();
  const viewerWindow = await opening;
  try {
    await expect(viewer).toHaveCount(0);
    await expect(dock.getByTestId("activity-panel")).toBeVisible();
    await fixture.publish(null, "active", publicSpell, [], undefined, hand);
    await expect(dock.getByTestId("stack-panel")).toBeVisible();
    await expect(dock.getByTestId("activity-panel")).toBeHidden();
    await page.getByTestId("tabletop-hand").getByRole("button", { name: /Inspectable card/ }).focus();
    await expect(viewerWindow.getByText("Inspectable card", { exact: true })).toBeVisible();
  } finally {
    await viewerWindow.close();
  }
  await expect(viewer).toBeVisible();
  await fixture.publish(null, "active", [], [], undefined, hand);
  await expect(open).toBeVisible();
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T36 changes floating preview settings independently of the dock", async ({ page }) => {
  await quietTable(page);
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  await page.route(new RegExp("/api/v1/cards/[^/]+/image[?]"), route => route.fulfill({
    contentType: "image/svg+xml",
    body: '<svg xmlns="http://www.w3.org/2000/svg" width="488" height="682"><rect width="100%" height="100%" fill="#35495c"/></svg>',
  }));
  const cards = [
    { id: "A2", cid: "00000001", n: "Lantern Drake", t: "Creature", p: 2, q: 3, o: "Flying" },
    { id: "A3", cid: "00000002", n: "Island Drake", t: "Creature", p: 4, q: 5, o: "Vigilance" },
  ];
  await fixture.publish(null, "active", [], cards);
  const field = page.getByTestId("meridian-field");
  const first = field.getByRole("button", { name: /^Inspect Lantern Drake/ });
  const other = field.getByRole("button", { name: /^Inspect Island Drake/ });
  const preview = page.getByTestId("hover-card-preview");
  const viewer = page.getByRole("region", { name: "Card viewer", exact: true });
  const menu = page.getByTestId("open-game-menu");

  async function settings() {
    await menu.press("Enter");
    await page.getByRole("button", { name: "Table settings", exact: true }).press("Enter");
    const details = page.getByTestId("table-settings");
    if (await details.getAttribute("open") === null) await details.locator(":scope > summary").press("Enter");
    return details;
  }

  await first.focus();
  await expect(preview).toContainText("Lantern Drake");
  const original = (await preview.boundingBox())!.width;
  const options = await settings();
  const mode = options.getByRole("combobox", { name: "Hover preview", exact: true });
  const size = options.getByRole("slider", { name: "Hover preview size", exact: true });
  await mode.selectOption("text-first", { timeout: 10000 });
  await size.press("Home");
  await expect(size).toHaveValue("0.6");
  await menu.press("Enter");

  await first.focus();
  const overlay = page.locator(".floating-card-preview[data-preview-text-first]");
  await expect(overlay.getByText("Current 2/3", { exact: true })).toBeVisible();
  await expect.poll(async () => (await preview.boundingBox())!.width).toBeLessThan(original * .75);
  const [text, art] = await Promise.all([
    preview.locator(".inspector-text").boundingBox(), preview.locator(".inspector-art").boundingBox(),
  ]);
  expect(text!.y + text!.height).toBeLessThanOrEqual(art!.y);

  await fixture.reloadAndWaitForStream();
  await fixture.publish(null, "active", [], cards);
  const persisted = await settings();
  const persistedMode = persisted.getByRole("combobox", { name: "Hover preview", exact: true });
  await expect(persistedMode).toHaveValue("text-first");
  await expect(persisted.getByRole("slider", { name: "Hover preview size", exact: true })).toHaveValue("0.6");
  await persistedMode.selectOption("off", { timeout: 10000 });
  await menu.press("Enter");

  await other.focus();
  await expect(preview).toHaveCount(0);
  await expect(viewer.getByText("Island Drake", { exact: true })).toBeVisible();
  await expect(viewer.getByRole("combobox", { name: "Card viewer contents", exact: true })).toHaveValue("text");
  expect(fixture.commands).toHaveLength(0);
});

async function openCardSizing(page: import("@playwright/test").Page) {
  await page.getByTestId("open-game-menu").press("Enter");
  await page.getByRole("button", { name: "Table settings", exact: true }).press("Enter");
  const settings = page.getByTestId("table-settings");
  if (await settings.getAttribute("open") === null) await settings.locator(":scope > summary").press("Enter");
  const size = settings.locator(".table-viewer-size > summary");
  await size.press("Enter");
  return { settings, size };
}

test("@browser-lifecycle @T36 resizes the fitted print and rules independently in both viewers", async ({ page }) => {
  await quietTable(page);
  test.slow();
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  const original = { id: "A3", cid: "00000001", n: "Readable Drake", t: "Creature", p: 5, q: 5,
    o: "Whenever you draw a card, gain 1 life." };
  await page.route("**/api/v1/cards/00000001/image?**", route => route.fulfill({
    contentType: "image/svg+xml",
    body: '<svg xmlns="http://www.w3.org/2000/svg" width="488" height="680"><rect width="488" height="680" fill="#2c5260"/></svg>',
  }));
  await fixture.publish(null, "active", [], [original]);
  await page.getByRole("button", { name: "Inspect Readable Drake", exact: true }).focus();
  const viewer = page.getByRole("region", { name: "Card viewer", exact: true });
  await viewer.getByLabel("Card viewer contents").selectOption("both");
  const art = viewer.locator(".inspector-art > img");
  const rules = viewer.getByLabel("Oracle text").locator("p").first();
  await expect(art).toBeVisible();
  const natural = await art.boundingBox();
  const baseFont = Number.parseFloat(await rules.evaluate(node => getComputedStyle(node).fontSize));

  const { settings, size } = await openCardSizing(page);
  const portrait = settings.getByRole("slider", { name: "Card size" });
  const text = settings.getByRole("slider", { name: "Rules text size" });
  await portrait.fill("65");
  await expect.poll(async () => (await art.boundingBox())!.height).toBeLessThan(natural!.height * .8);
  await expect.poll(async () => Number.parseFloat(await rules.evaluate(node => getComputedStyle(node).fontSize))).toBe(baseFont);
  const reducedArt = (await art.boundingBox())!.height;

  await text.fill("125");
  await text.press("ArrowRight");
  await expect(text).toHaveValue("130");
  await expect.poll(async () => Number.parseFloat(await rules.evaluate(node => getComputedStyle(node).fontSize))).toBeGreaterThan(baseFont);
  expect((await art.boundingBox())!.height).toBeCloseTo(reducedArt, 0);
  await portrait.focus();
  await portrait.hover();
  await page.mouse.wheel(0, -50);
  await expect(portrait).toHaveValue("70");
  await portrait.press("Escape");
  await expect(portrait).toBeHidden();
  await expect(size).toBeFocused();
  await page.getByTestId("open-game-menu").press("Enter");

  await viewer.getByRole("combobox", { name: "Card viewer contents" }).selectOption("card");
  await expect(art).toBeVisible();
  await expect(rules).toHaveCount(0);
  await viewer.getByRole("button", { name: "Show current details" }).click();
  await expect(rules).toBeVisible();
  await viewer.getByRole("combobox", { name: "Card viewer contents" }).selectOption("text");
  await expect(art).toHaveCount(0);
  await expect(rules).toBeVisible();
  const open = viewer.getByRole("button", { name: "Open in window" });
  const opening = page.waitForEvent("popup");
  await open.click();
  const popup = await opening;
  try {
    await expect(popup.getByRole("combobox", { name: "Card viewer contents" })).toHaveValue("both");
    await popup.locator("summary").filter({ hasText: "Size" }).click();
    await expect(popup.getByRole("slider", { name: "Card size" })).toHaveValue("70");
    await expect(popup.getByRole("slider", { name: "Rules text size" })).toHaveValue("130");
    const fontSize = () => popup.getByLabel("Oracle text").locator("p").first().evaluate(node =>
      Number.parseFloat(getComputedStyle(node).fontSize));
    const at130 = await fontSize();
    await popup.getByRole("slider", { name: "Rules text size" }).fill("145");
    await expect.poll(fontSize).toBeCloseTo(at130 * 145 / 130);
  } finally {
    await popup.close();
  }
  await expect(viewer).toBeVisible();
  const reload = await page.context().newPage();
  try {
    const reopened = await table(reload, {}, "A", "/tabletop");
    await reopened.publish(null, "active", [], [original]);
    const restored = reload.getByRole("region", { name: "Card viewer", exact: true });
    await expect(restored.getByRole("combobox", { name: "Card viewer contents" })).toHaveValue("text");
    const {settings: saved} = await openCardSizing(reload);
    await expect(saved.getByRole("slider", { name: "Card size" })).toHaveValue("70");
    await expect(saved.getByRole("slider", { name: "Rules text size" })).toHaveValue("145");
    await saved.getByRole("button", { name: "Reset sizes" }).click();
    await expect(saved.getByRole("slider", { name: "Card size" })).toHaveAttribute("aria-valuetext", "Fit");
    await expect(saved.getByRole("slider", { name: "Rules text size" })).toHaveValue("100");
    expect(reopened.commands).toHaveLength(0);
  } finally {
    await reload.close();
  }
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T23 @T36 updates modified rules in the popout and rejects a late hidden face", async ({ page }) => {
  await quietTable(page);
  const fixture = await table(page, {}, "A", "/tabletop");
  const printed = { cid: "00000011", n: "Printed Drake", t: "Creature", p: 5, q: 5,
    k: ["Flying", "Ward {1}"], o: "Flying\nWard {1}" };
  const day = { cid: "00000012", n: "Day Aspect", t: "Creature", p: 3, q: 3,
    faces: [
      { n: "Day Aspect", t: "Creature", o: "Defender" },
      { n: "Night Aspect", t: "Creature", o: "Night rules" },
    ] };
  const replacement = { cid: "00000013", n: "Visible replacement", t: "Creature", p: 4, q: 4, o: "Replacement rules" };
  const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="488" height="680"><rect width="488" height="680" fill="teal"/></svg>';
  let artRequestUrl: string | undefined;
  let artSettled = false;
  let releaseArt: () => void = () => {};
  const held = new Promise<void>(resolve => { releaseArt = resolve; });
  const artworkPattern = /\/api\/v1\/cards\/0000001[123]\/image\?/;
  async function serveArt(route: Route) {
    const url = new URL(route.request().url());
    const pending = url.pathname.includes(replacement.cid) && url.searchParams.get("preview_width") === "976";
    if (pending) {
      artRequestUrl = url.href;
      await held;
    }
    try {
      await route.fulfill({ contentType: "image/svg+xml", body: svg });
    } catch (error) {
      if (!pending) throw error;
      // The hidden face may have detached the image before its response arrived.
    } finally {
      if (pending) artSettled = true;
    }
  }
  await page.route(artworkPattern, serveArt);
  fixture.setDefinitions([printed, day, replacement]);
  const id = "A1";
  const trigger = "Whenever this attacks, draw a card.";
  await fixture.publish(null, "active", [], [{ ...printed, id, p: 7, q: 7,
    display_v1: { keywords: ["Ward {2}", "Trample"], text_mode: "override", text: "Ward {2}\nTrample\n" + trigger,
      stats: { base: ["5", "5"], reasons: [{ operation: "modify_power_toughness", p: 2, q: 2, source: "Giant Growth" }] } },
  }]);
  const anchor = page.locator('[data-scene-key="A1"]');
  await expect(anchor.locator('[data-ability="ward {2}"]')).toBeVisible();
  await anchor.focus();
  const viewer = page.getByRole("region", { name: "Card viewer", exact: true });
  await expect(viewer.getByLabel("Current rules text")).toContainText(trigger);
  await expect(viewer.getByLabel("Gained abilities").filter({hasText:"Trample"})).toHaveCount(1);
  await expect(viewer.getByLabel("Lost abilities").filter({hasText:"Flying"})).toHaveCount(1);
  await expect(viewer.getByText("Current 7/7", { exact: true })).toBeVisible();
  await expect(viewer.locator('[title="Printed 5/5"]')).toBeVisible();
  const opening = page.waitForEvent("popup");
  await viewer.getByRole("button", { name: "Open in window" }).click();
  const popup = await opening;
  await popup.route(artworkPattern, serveArt);
  try {
    await expect(popup.getByLabel("Current rules text")).toContainText(trigger);
    await expect(popup.getByLabel("Gained abilities").filter({hasText:"Trample"})).toHaveCount(1);
    await fixture.publish(null, "active", [], [{ ...printed, id }]);
    await expect(popup.getByText("Current 5/5", { exact: true })).toBeVisible();
    await expect(popup.getByLabel("Gained abilities")).toHaveCount(0);
    await expect(popup.getByLabel("Lost abilities")).toHaveCount(0);
    await expect(popup.getByText(trigger)).toHaveCount(0);
    await expect(anchor.locator('[data-ability="ward {1}"]')).toBeVisible();

    await fixture.publish(null, "active", [], [{ ...printed, id,
      display_v1: { keywords: ["Flying", "Shadow"], text_mode: "override", text: "Flying\nShadow" },
    }]);
    await expect(anchor).toHaveAccessibleName(/Flying, Shadow/);
    await expect(anchor.locator('[data-ability="shadow"]')).toHaveText("Shadow");
    await expect(popup.getByLabel("Current abilities")).toContainText("Shadow");
    await fixture.publish(null, "active", [], [{ ...printed, id,
      display_v1: { keywords: [], text_mode: "override", text: "" },
    }]);
    await expect(anchor.locator("[data-ability]")).toHaveCount(0);
    await expect(popup.getByLabel("Current abilities")).toHaveCount(0);
    await expect(popup.getByLabel("Lost abilities").filter({hasText:"Flying"})).toHaveCount(1);

    await fixture.publish(null, "active", [], [{ ...day, id, face: 0 }]);
    await page.bringToFront();
    await anchor.evaluate((node: HTMLElement) => node.blur());
    await anchor.focus();
    await expect(popup.getByText("Day Aspect", { exact: true }).first()).toBeVisible();
    await popup.bringToFront();
    await popup.getByRole("button", { name: "Night Aspect", exact: true }).click();
    await expect(popup.getByText("Night rules")).toBeVisible();
    await fixture.publish(null, "active", [], [{ ...day, id, face: 1, n: "Night Aspect", k: ["Lifelink"], o: "Night rules" }]);
    await expect(popup.getByLabel("Current abilities")).toContainText("Lifelink");
    await fixture.publish(null, "active", [], [{ ...day, id, face: 0 }]);
    await popup.getByRole("button", { name: "Night Aspect", exact: true }).click();
    await expect(popup.getByText("Night rules")).toBeVisible();
    await fixture.publish(null, "active", [], [{ ...replacement, id }]);
    await page.bringToFront();
    await anchor.evaluate((node: HTMLElement) => node.blur());
    await anchor.focus();
    await expect(popup.getByText("Replacement rules")).toBeVisible();
    await expect(popup.locator('img[src*="/00000013/"]')).toHaveAttribute("src", /preview_width=976$/);
    await expect.poll(() => artRequestUrl ? new URL(artRequestUrl).searchParams.get("face") : null).toBe("0");
    await fixture.publish(null, "active", [], [{ id, fd: 1, n: "?" }]);
    await expect(popup.getByText("Visible replacement", { exact: true })).toHaveCount(0);
    releaseArt();
    await expect.poll(() => artSettled).toBe(true);
    await expect(popup.getByText("Replacement rules")).toHaveCount(0);
    await expect(popup.locator('img[src*="/00000013/"]')).toHaveCount(0);
  } finally {
    releaseArt();
    await popup.close();
  }
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T23 @T36 announces a single live card update to the focused or pinned inspector", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  const printed = { cid: "00000021", n: "Airwatch Scout", t: "Creature", p: 2, q: 2, o: "Flying", k: ["Flying"] };
  const card = { ...printed, id: "A31" };
  const neighbor = { ...printed, id: "A32" };
  fixture.setDefinitions([printed]);
  await fixture.publish(null, "active", [], [card, neighbor]);
  const viewer = page.getByRole("region", { name: "Card viewer", exact: true });
  const status = viewer.getByRole("status", { name: "Card updates" });
  const updateLabel = viewer.locator(".table-viewer-update");
  const anchor = page.locator("[data-scene-key='A31']");

  // The WebGL canvas receives pointer events at the projected DOM anchor.
  await expect(anchor).toBeInViewport();
  const cardBox = await anchor.boundingBox();
  if (!cardBox) throw new Error("Missing projected Airwatch Scout bounds");
  await page.mouse.move(cardBox.x + cardBox.width / 2, cardBox.y + cardBox.height / 2);
  await expect(viewer.getByTestId("card-inspector")).toContainText("Airwatch Scout");
  await expect(updateLabel).toBeHidden();
  await fixture.publish(null, "active", [], [{ ...card, p: 3, q: 3 }, neighbor]);
  await expect(updateLabel).toHaveCount(0);
  await expect(viewer.getByTestId("card-inspector")).toContainText("Current 3/3");
  await expect(status).toBeEmpty();

  await anchor.focus();
  const granted = {
    ...card,
    p: 4, q: 4, ctr: { "+1/+1": 1 },
    display_v1: {
      keywords: ["Flying", "Vigilance"],
      text_mode: "override",
      text: "Flying\\nVigilance\\nWhenever this attacks, draw a card.",
    },
  };
  await fixture.publish(null, "active", [], [granted, neighbor]);
  await expect(status).toHaveText("Updated power and toughness, abilities, rules text, and counters.");
  await expect(viewer.getByLabel("Current rules text")).toContainText("Whenever this attacks");
  await expect(anchor).toBeFocused();

  await viewer.getByRole("button", { name: "Pin card", exact: true }).click();
  const opened = page.waitForEvent("popup");
  await viewer.getByRole("button", { name: "Open in window" }).click();
  const popup = await opened;
  try {
    await expect(popup.getByText("Current 4/4")).toBeVisible();
    const popupStatus = popup.getByRole("status", { name: "Card updates" });
    await expect(popupStatus).toBeEmpty();
    await fixture.publish(null, "active", [], [card, neighbor]);
    await expect(popupStatus).toHaveText("Updated power and toughness, abilities, rules text, and counters.");
    await expect(popup.getByText("Current 2/2")).toBeVisible();
    await fixture.publish(null, "active", [], [{ id: card.id, n: "?", fd: 1 }, neighbor]);
    await expect(popupStatus).toBeEmpty();
    await expect(popup.getByText(/Whenever this attacks/)).toHaveCount(0);
  } finally {
    await popup.close();
  }
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T35 loans the viewer room for a short stack until the divider is moved", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  const rows = Array.from({ length: 12 }, (_, i) => ({
    id: "S" + i, n: "Spell " + i, ctl: "B", kind: "spell",
  }));
  const viewer = page.locator("[data-meridian-viewer-slot]");
  const handle = page.getByRole("separator", { name: "Resize card viewer and activity" });
  const height = () => viewer.evaluate(node => node.clientHeight);
  await fixture.publish(null, "active", []);
  await expect(handle).toBeVisible();
  const initial = await height();
  await fixture.publish(null, "active", rows.slice(0, 1));
  await expect.poll(height).toBeGreaterThan(initial + 80);
  const reading = await height();
  await fixture.publish(null, "active", rows.slice(0, 2));
  await expect(page.getByTestId("stack-panel").getByRole("listitem")).toHaveCount(2);
  expect(await height()).toBe(reading);
  await fixture.publish(null, "active", rows);
  await expect.poll(height).toBe(initial);
  await expect(page.locator("[data-stack-ref='S9']").first()).toBeInViewport({ ratio: 1 });
  await handle.press("ArrowUp");
  await expect.poll(height).toBe(initial - 20);
  await fixture.publish(null, "active", rows.slice(0, 1));
  await expect(page.getByTestId("stack-panel").getByRole("listitem")).toHaveCount(1);
  expect(await height()).toBe(initial - 20);
  await fixture.publish(null, "active", []);
  await expect(page.getByTestId("activity-panel")).toBeVisible();
  expect(await height()).toBe(initial - 20);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T35 resizes viewer and activity together and highlights public stack sources", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  const source = { id: "A4", n: "Source artifact", t: "Artifact" };
  const hand = [{ id: "A5", n: "Visible hand card", t: "Instant" }];
  await fixture.publish(null, "active", [], [source], [], hand);
  const viewer = page.locator("[data-meridian-viewer-slot]");
  const lower = page.locator("[data-meridian-activity-slot]");
  const handle = page.getByRole("separator", { name: "Resize card viewer and activity" });
  const before = (await viewer.boundingBox())!;
  const bottom = (await lower.boundingBox())!;
  const divider = (await handle.boundingBox())!;
  await page.mouse.move(divider.x + divider.width / 2, divider.y + divider.height / 2);
  await page.mouse.down();
  await page.mouse.move(divider.x + divider.width / 2, divider.y - 42, { steps: 4 });
  await page.mouse.up();
  const resized = (await viewer.boundingBox())!;
  expect(resized.height).toBeLessThan(before.height - 30);
  expect((await lower.boundingBox())!.height).toBeGreaterThan(bottom.height + 30);
  const fillers = Array.from({ length: 10 }, (_, index) => ({ id: `S${index + 3}`, n: `Stack entry ${index + 3}`, kind: "spell", ctl: "A" }));
  await fixture.publish(null, "active", [
    { id: "S1", n: "Artifact ability", ctl: "A", kind: "activated_ability", trace: { source: { ref: source.id } } },
    { id: "S2", n: "Spell cast from hand", ctl: "B", kind: "spell", trace: { origin: "hand" } },
    ...fillers,
  ], [source], [], hand);
  await expect(viewer.getByRole("region", { name: "Card viewer" })).toBeVisible();
  await expect(lower.getByTestId("activity-panel")).toBeHidden();
  const stack = lower.getByTestId("stack-panel");
  await expect(stack.getByRole("listitem")).toHaveCount(12);
  await expect(stack.locator("[data-stack-ref='S10']")).toBeInViewport({ ratio: 1 });
  const glowingCard = page.locator("button[data-card-ref='A4']");
  await stack.getByRole("button", { name: /Artifact ability/ }).first().hover();
  await expect(glowingCard).toHaveAttribute("data-stack-source", "true");
  await stack.getByRole("button", { name: /Spell cast from hand/ }).first().hover();
  await expect(glowingCard).not.toHaveAttribute("data-stack-source", "true");
  await expect(page.getByTestId("player-B").locator("[data-stack-source]")).toBeVisible();
  await fixture.publish(null, "active", [], [source], [], hand);
  await expect(lower.getByTestId("activity-panel")).toBeVisible();
  expect((await viewer.boundingBox())!.height).toBeCloseTo(resized.height, 0);
});

test("@browser-lifecycle @T10 @T12 keeps split combat connected across the opponent window", async ({ page }) => {
  await quietTable(page);
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const creature = (id: string) => ({ id, n: "Creature " + id, t: "Creature", p: 2, q: 2 });
  const attackers = ["A10", "A11", "A12"].map(creature);
  const defender = creature("B10");
  const attack = { A10: "B", A11: "C", A12: "D" };
  fixture.setAdditionalBoards({ C: { in: 1, life: 40, bf: [creature("C10")] }, D: { in: 1, life: 40, bf: [] } });
  fixture.showTurn("A", "combat", "declare_blockers");
  fixture.showCombat({ atk: attack, blk: { A10: ["B10"] } });
  const publish = () => fixture.publish(null, "active", [], attackers, [defender]);
  await publish();
  const arrows = page.getByTestId("target-arrow-layer");
  await expect(arrows).toHaveAttribute("data-attack-arrow-count", "2");
  await expect(arrows).toHaveAttribute("data-block-arrow-count", "1");
  await page.getByTestId("open-game-menu").click();
  await page.getByRole("button", { name: "Table settings", exact: true }).click();
  await page.locator("summary").filter({ hasText: /^Detach boards$/ }).click();
  for (const seat of ["C", "D"]) await page.getByRole("checkbox", { name: "Seat " + seat, exact: true }).check();
  const opening = page.waitForEvent("popup");
  await page.getByRole("button", { name: "Open detached boards" }).click();
  const boards = await opening;
  await boards.setViewportSize({ width: 900, height: 720 });
  const remote = boards.getByTestId("target-arrow-layer");
  for (const context of [page, boards]) {
    for (const seat of ["C", "D"]) {
      await expect(context.locator('[data-window-link="attack-A-' + seat + '"]')).toBeInViewport({ ratio: 1 });
    }
    await expect(context.getByTestId("target-arrow-layer")).toHaveAttribute("data-attack-arrow-count", "2");
  }
  await expect(remote).toHaveAttribute("data-block-arrow-count", "0");
  fixture.showCombat({ atk: attack, blk: { A10: ["B10"], A11: ["C10"] } });
  await publish();
  for (const context of [page, boards]) {
    await expect(context.locator('[data-window-link="attack-A-C"]')).toHaveCount(0);
    await expect(context.locator('[data-window-link="block-C-A"]')).toBeInViewport({ ratio: 1 });
    await expect(context.getByTestId("target-arrow-layer")).toHaveAttribute("data-attack-arrow-count", "1");
  }
  await expect(remote).toHaveAttribute("data-block-arrow-count", "1");
  await expect(arrows).toHaveAttribute("data-block-arrow-count", "2");
  fixture.showCombat({ atk: {}, blk: {} });
  await publish();
  await expect(boards.locator("[data-window-link]")).toHaveCount(0);
  await expect(page.locator("[data-window-link]")).toHaveCount(0);
  await boards.close();
  await expect(page.getByTestId("battlefield-C")).toBeVisible();
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T12 selects an opponent target in a companion and confirms on Meridian", async ({ page }) => {
  await quietTable(page);
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoMana: false }, "A", "/tabletop");
  const spell = { id: "A17", n: "Murder", t: "Instant", o: "Destroy target creature." };
  const creature = { id: "B20", n: "Remote creature", t: "Creature", p: 2, q: 2, k: ["Flying"],
    display_v1: { text_mode: "override", text: "When this attacks, draw a card." } };
  const offer: Decision = { id: "companion-target", kind: "priority", actor: "A", sim: 0, allow: ["cast", "pass"],
    cap: "cap:companion-target", ctx: {}, legal_actions: [
      { id: "cast:A17", action: "cast", card: "A17", label: "Cast Murder",
        form: { v: 1, fields: [{ name: "targets", label: "Targets", control: "targets", required: true,
          schema: { groups: [{ id: "creature", label: "Target creature", min: 1, max: 1, legal_refs: ["B20"] }] } }] } },
      { id: "pass", action: "pass" },
    ] };
  await fixture.publish(offer, "active", [], [], [creature], [spell]);
  await page.getByTestId("open-game-menu").click();
  await page.getByRole("button", { name: "Table settings", exact: true }).click();
  await page.locator("summary").filter({ hasText: /^Detach boards$/ }).click();
  await page.getByRole("checkbox", { name: "Seat B", exact: true }).check();
  const open = page.getByRole("button", { name: "Open detached boards" });
  await page.evaluate(() => {
    const original = window.open;
    window.open = () => null;
    document.addEventListener("allow-fixture-popup", () => { window.open = original; }, { once: true });
  });
  await open.click();
  await expect(page.getByText("Allow pop-ups to open the opponent boards.")).toBeVisible();
  await expect(page.getByTestId("battlefield-B")).toBeVisible();

  const companionStreams: string[] = [];
  page.context().on("page", tab => tab.on("websocket", socket => companionStreams.push(socket.url())));
  await page.evaluate(() => document.dispatchEvent(new Event("allow-fixture-popup")));
  const detachedWindow = page.waitForEvent("popup");
  await open.click();
  const detached = await detachedWindow;
  const opponent = detached.getByRole("region", { name: "Detached opponent battlefields" });
  const target = detached.locator('[data-card-ref="B20"]').first();
  await expect(opponent).toBeVisible();
  await expect(page.getByText("Allow pop-ups to open the opponent boards.")).toHaveCount(0);
  await expect(target.getByText("Remote creature", { exact: true })).toBeVisible();
  await expect(page.getByTestId("battlefield-B")).toHaveCount(0);
  await expect(page.getByTestId("battlefield-C")).toBeVisible();
  await expect(detached.getByText("Murder", { exact: true })).toHaveCount(0);
  await target.focus();
  const viewer = detached.getByRole("complementary", { name: "Stack and card viewer" });
  await expect(viewer.getByLabel("Current rules text")).toContainText("When this attacks, draw a card.");
  await viewer.getByLabel("Current rules text").click();
  await detached.setViewportSize({ width: 900, height: 720 });
  await expect.poll(async () => (await viewer.boundingBox())?.width ?? 0).toBeGreaterThanOrEqual(210);
  await expect(viewer.getByText("The stack is empty")).toHaveCount(0);
  await fixture.publish(offer, "active", [], [], [{ ...creature, p: 3 }], [spell]);
  await expect(viewer.getByText("Current 3/2", { exact: true })).toBeVisible();
  await fixture.publish(offer, "active", [], [], [{ id: "B20", n: "?", fd: 1, t: "Creature", p: 2, q: 2 }], [spell]);
  await expect(viewer.getByText("When this attacks, draw a card.", { exact: true })).toHaveCount(0);
  await expect(viewer.getByText("Remote creature", { exact: true })).toHaveCount(0);
  await fixture.publish(offer, "active", [], [], [creature], [spell]);

  const inHand = page.getByTestId("tabletop-hand").getByRole("button", { name: /Murder/ });
  await inHand.click();
  await expect(inHand).toHaveAttribute("data-latched", "true");
  await inHand.click();
  const dock = page.getByTestId("adaptive-decision");
  await expect(dock.getByRole("button", { name: "Target 1 creature", exact: true })).toBeVisible();
  await target.click();
  await expect(dock.getByText("1 selected", { exact: true })).toBeVisible();
  for (const context of [page, detached]) {
    await expect(context.locator('[data-window-link="target-A-B"]')).toBeInViewport({ ratio: 1 });
    await expect(context.getByTestId("target-arrow-layer")).toHaveAttribute("data-arrow-count", "1");
  }
  await expect(detached.getByRole("status").filter({ hasText: "Confirm on main table" })).toBeVisible();
  await expect(detached.getByTestId("target-arrow-layer")).not.toHaveAttribute("data-source-ref", "A17");
  await expect(detached.getByText("Murder", { exact: true })).toHaveCount(0);
  await expect(detached.getByTestId("submit-choice")).toHaveCount(0);
  expect(fixture.commands).toHaveLength(0);
  await detached.close();
  await expect(page.locator("[data-window-link]")).toHaveCount(0);
  await expect(page.getByTestId("battlefield-B")).toBeVisible();
  await page.getByTestId("open-game-menu").click();
  await page.getByRole("button", { name: "Table settings", exact: true }).click();
  await page.locator("summary").filter({ hasText: /^Detach boards$/ }).click();
  await expect(page.getByRole("checkbox", { name: "Seat B", exact: true })).toBeChecked();
  const reopenedWindow = page.waitForEvent("popup");
  await open.click();
  const reopened = await reopenedWindow;
  await expect(reopened.locator('[data-card-ref="B20"]').first()).toHaveAttribute("aria-pressed", "true");
  await expect(reopened.locator('[data-window-link="target-A-B"]')).toBeVisible();
  await reopened.close();
  // Keep the accepted cast and receipt in the same simulated window
  // while the software GPU is compiling its first frame.
  // Use one timestamp for both calls so software rendering between round trips
  // cannot move the clock past a deadline calculated inside the page.
  const pausedAt = Date.now();
  await page.clock.install({ time: pausedAt - 60_000 });
  await page.clock.pauseAt(pausedAt);
  await dock.getByTestId("submit-choice").press("Enter");
  await expect.poll(() => fixture.commands.length).toBe(1);
  expect(fixture.commands[0].choices).toEqual({ targets: { creature: ["B20"] } });
  expect(companionStreams).toEqual([]);
});

test("@browser-lifecycle @T22 keeps the selected stack copy as representatives split or leave", async ({ page }) => {
  await quietTable(page);
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  const token = { n: "Fixture Construct", t: "Token Artifact Creature — Construct", tok: 1, p: 1, q: 1 };
  const copies = Array.from({ length: 500 }, (_, index) => ({ ...token, id: "Copy" + (index + 1) }));
  await fixture.publish(null, "active", [], copies, []);
  const representative = page.getByTestId("own-battlefield").locator('[data-card-ref="Copy1"]');
  await expect(representative).toContainText("×500");
  await representative.press("Enter");
  const gallery = page.locator("[data-battlefield-group]:popover-open");
  await gallery.getByRole("button", { name: "Choose a copy", exact: true }).click();
  const ordinal = gallery.getByRole("spinbutton");
  const selected = gallery.getByRole("button", { name: "Fixture Construct", exact: true });
  await ordinal.fill("500");
  await expect(selected).toBeVisible();

  const remaining = copies.filter(card => card.id !== "Copy2");
  await fixture.publish(null, "active", [], remaining, []);
  await expect(ordinal).toHaveValue("499");
  await selected.focus();
  const anchor = (await gallery.boundingBox())!;
  const split = remaining.map(card => card.id === "Copy1" ? { ...card, tap: 1 }
    : card.id === "Copy4" ? { ...card, k: ["Flying"] } : card);
  await fixture.publish(null, "active", [], split, []);
  await expect(ordinal).toHaveValue("497");
  await expect(selected).toBeFocused();
  await expect(page.getByTestId("own-battlefield").locator('[data-card-ref="Copy1"]')).toHaveAttribute("data-tapped", "true");
  const flyingCopy = page.getByTestId("own-battlefield").locator('[data-card-ref="Copy4"]');
  await expect(flyingCopy).toHaveAccessibleName("Inspect Fixture Construct, Flying");
  await expect(flyingCopy.locator('[data-ability="flying"]')).toBeVisible();
  const updated = (await gallery.boundingBox())!;
  expect(Math.abs(updated.x - anchor.x)).toBeLessThan(1);
  expect(Math.abs(updated.y - anchor.y)).toBeLessThan(1);

  const afterLeadLeft = split.filter(card => card.id !== "Copy3");
  await fixture.publish(null, "active", [], afterLeadLeft, []);
  await expect(ordinal).toHaveValue("496");
  await expect(selected).toBeFocused();

  const twelfth = afterLeadLeft.filter(card => card.id !== "Copy1" && card.id !== "Copy4")[11].id;
  await ordinal.fill("12");
  await selected.focus();
  const pressed = (await selected.boundingBox())!;
  await page.mouse.move(pressed.x + pressed.width / 2, pressed.y + pressed.height / 2);
  await page.mouse.down();
  await fixture.publish(null, "active", [], afterLeadLeft.filter(card => card.id !== twelfth), []);
  await page.mouse.up();
  await expect(ordinal).toHaveValue("");
  await expect(gallery.getByRole("status")).toHaveText("This copy is no longer in the group.");
  const unavailable = gallery.getByRole("button", { name: "Copy unavailable" });
  await expect(unavailable).toHaveAttribute("aria-disabled", "true");
  await expect(unavailable).toBeFocused();
  await unavailable.press("Enter");
  await expect(gallery).toBeVisible();

  await ordinal.fill("12");
  await expect(selected).toBeVisible();
  expect(fixture.commands).toHaveLength(0);
});



test("@browser-lifecycle @T22 keeps the board geometry steady while a hand pointer is captured", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  await fixture.publish(null, "active", [], [{ id: "BoardCard", n: "Board permanent", t: "Artifact" }], [],
    [{ id: "HeldCard", n: "Hand card", t: "Sorcery" }]);
  const field = page.getByTestId("meridian-field");
  const card = page.getByTestId("own-battlefield").locator('[data-card-ref="BoardCard"]');
  const fan = page.getByTestId("tabletop-hand").locator('[data-fan-entry="HeldCard"]');
  await expect(fan).toBeVisible();
  await expect(card).toBeVisible();
  await fan.hover();
  const relativeCard = async () => {
    const [item, frame] = await Promise.all([card.boundingBox(), field.boundingBox()]);
    return { x: item!.x - frame!.x, y: item!.y - frame!.y, width: item!.width, height: item!.height };
  };
  const before = await relativeCard();
  const difference = (next: typeof before) => Math.max(
    Math.abs(next.x - before.x), Math.abs(next.y - before.y),
    Math.abs(next.width - before.width), Math.abs(next.height - before.height),
  );

  const handle = (await fan.boundingBox())!;
  const press = { x: handle.x + handle.width / 2, y: Math.min(752, handle.y + handle.height / 2) };
  await page.mouse.move(press.x, press.y);
  await page.mouse.down();
  try {
    await page.mouse.move(press.x + 2, press.y - 2);
    await expect(field).toHaveAttribute("data-board-captured", "true");
    await page.setViewportSize({ width: 960, height: 650 });
    await expect.poll(() => page.evaluate(() => innerWidth)).toBe(960);
    expect(difference(await relativeCard())).toBeLessThan(0.05);
  } finally {
    // Keep the up event inside the resized content viewport in both browser drivers.
    await page.mouse.move(press.x, Math.min(press.y, 610));
    await page.mouse.up();
  }
  await expect(field).not.toHaveAttribute("data-board-captured", "true");
  await expect.poll(async () => difference(await relativeCard())).toBeGreaterThan(1);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T22 fits signed and mixed counters above stats on a crowded table", async ({page}) => {
  await page.setViewportSize({width:1366,height:768});
  const fixture=await table(page,{autoPass:false},"A","/tabletop");
  const counters:Record<string,number>[]=[
    {"+1/+1":3},{"-1/-1":2},{"+1/+1":9999},{"-1/-1":128671},{"+1/+1":332,charge:4},
    {charge:11,shield:5,stun:2},{"-1/-1":2,flying:1},{shield:4},{charge:129}
  ];
  const creatures=counters.map((ctr,i)=>({id:"B"+(20+i),n:"Sentinel "+i,t:"Creature",p:i+3,q:i+3,ctr,tap:i%3===2}));
  fixture.setAdditionalBoards({C:{in:1,life:40,bf:[]},D:{in:1,life:40,bf:[]}});
  await fixture.publish(null,"active",[],[],creatures);
  const field=page.getByTestId("meridian-field");
  const cards=field.locator('[data-seat="B"] [data-scene-key]:has([data-battlefield-counters])');
  await expect(cards).toHaveCount(9);
  await expect(cards.locator('[data-battlefield-counter="+1/+1"]').first()).toHaveText("3");
  await expect(cards.locator('[data-counter-symbol="+1/+1"]').first()).toBeVisible();
  await expect(field.locator('[data-scene-key="B21"] [data-battlefield-counter]')).toHaveText("2");
  await expect(field.locator('[data-scene-key="B23"]')).toHaveAccessibleDescription(/128671 -1[/]-1 counters/);
  const tapped=field.locator('[data-scene-key="B25"]');
  await expect(tapped).toHaveAccessibleDescription(/11 charge counters.*5 shield counters.*2 stun counters/);
  await expect.poll(()=>cards.evaluateAll(nodes=>nodes.filter(node=>{
    const track=node.querySelector("[data-battlefield-counters]")!.getBoundingClientRect();
    const stats=node.querySelector("[data-power-toughness]")!.getBoundingClientRect();
    const rect=node.getBoundingClientRect();
    return track.bottom > stats.top || track.right>rect.right || track.left<rect.left ||
       [...node.querySelectorAll("[data-battlefield-counters] b")].some(b=>b.scrollWidth>b.clientWidth+1);
  }).map(n=>n.getAttribute("data-scene-key")))).toEqual([]);
  await tapped.focus();
  const viewer=page.getByRole("region",{name:"Card viewer",exact:true});
  await expect(viewer.locator('[data-counter-name="shield"]')).toContainText("5");
  await expect(viewer.locator('[data-counter-name="stun"]')).toContainText("2");
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T22 keeps both faces selectable in a short text viewer", async ({page}) => {
  await page.setViewportSize({width: 1440, height: 810});
  const fixture = await table(page, {}, "A", "/tabletop");
  const front = { n:"Wedding Announcement", t:"Enchantment", o:"At the beginning of your end step, put an invitation counter on this enchantment. ".repeat(5) };
  const back = { n:"Wedding Festivity", t:"Enchantment", o:"Creatures you control get +1/+1." };
  const wedding = { ...front, cid:"00000012", faces:[front, back] };
  fixture.setDefinitions([wedding]);
  await fixture.publish(null, "active", [], [{...wedding, id:"A91", ctr:{invitation:2}}], []);
  await page.getByLabel("Card viewer contents").selectOption("text");
  const card = page.getByTestId("own-battlefield").getByRole("button", {name:"Inspect Wedding Announcement"});
  await card.focus();
  const panel = page.getByTestId("card-inspector");
  for (const name of [back.n, front.n]) {
    const tab = panel.getByRole("button", {name, exact:true});
    await expect(tab).toBeInViewport({ratio: .99});
    await tab.click();
    await expect(tab).toHaveAttribute("aria-pressed", "true");
  }
  await card.click({force:true});
  const pinned = page.getByTestId("pinned-permanent");
  await expect(pinned).toBeVisible();
  await pinned.getByRole("button", {name:back.n, exact:true}).click();
  await expect(pinned).toContainText(back.o);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T22 explains the invitation emblem in the card viewer", async ({ page }) => {
  const fixture = await table(page, {}, "A", "/tabletop");
  await fixture.publish(null, "active", [], [{id:"A91", n:"Wedding Announcement", t:"Enchantment", ctr:{invitation:1}}], []);
  const card = page.getByTestId("own-battlefield").getByRole("button", {name:"Inspect Wedding Announcement"});
  await expect(card.locator('[data-battlefield-counter="invitation"]')).toHaveText("1");
  await expect(card.locator('[data-counter-symbol="invitation"]')).toBeVisible();
  await card.focus();
  const viewer = page.getByRole("region", { name: "Card viewer", exact: true });
  await expect(viewer.locator('[data-counter-name="invitation"]')).toContainText("invitation");
  await expect(viewer.locator('[data-counter-name="invitation"] svg')).toBeVisible();
});

test("@browser-lifecycle @T22 keeps exact dense counters, damage and negative stats available", async ({ page }, info) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  const counters = { charge: 123456, ...Object.fromEntries(Array.from({ length: 19 }, (_, index) =>
    ["counter " + String(index + 1).padStart(2, "0"), index + 1])) };
  const card = { id: "LargeCounterCard", n: "Fixture Construct", t: "Token Artifact Creature", tok: 1,
    p: -1, q: 0, dmg: 11, ctr: counters };
  await fixture.publish(null, "active", [], [card], []);
  const battlefield = page.getByTestId("own-battlefield");
  const slab = battlefield.getByRole("button", { name: "Inspect Fixture Construct", exact: true });
  await expect(slab).toBeVisible();
  await expect(slab).toHaveAccessibleDescription(/Power and toughness -1\/0\. 11 damage marked\. 123456 charge counters/);
  // At a laptop width the charge emblem and one aggregate conserve the
  // art. The larger desktop restores two explicit types.
  await expect(slab.locator("[data-battlefield-counter]")).toHaveCount(1);
  await expect(slab.locator('[data-battlefield-counter="charge"]')).toHaveText("123k+");
  await expect(slab.locator('[data-battlefield-counter="charge"] svg')).toBeVisible();
  await expect(slab.locator("[data-counter-overflow]")).toHaveText("+19");
  await page.setViewportSize({width:2560,height:1440});
  await expect(slab.locator("[data-battlefield-counter]")).toHaveCount(2);
  await expect(slab.locator('[data-battlefield-counter="charge"]')).toHaveText("123k+");
  await expect(slab.locator("[data-counter-overflow]")).toHaveText("+18 types");
  await expect(slab.locator("[data-remaining-toughness]")).toHaveText("0");
  const track = (await slab.locator("[data-battlefield-counters]").boundingBox())!;
  const rect = (await slab.boundingBox())!;
  expect(track.x).toBeGreaterThan(rect.x);
  expect(track.x + track.width).toBeLessThanOrEqual(rect.x + rect.width);

  await slab.focus();
  const viewer = page.getByRole("region", { name: "Card viewer", exact: true });
  const rows = viewer.getByRole("list", { name: "Counters", exact: true });
  await expect(rows.getByRole("listitem")).toHaveCount(20);
  await expect(rows.locator('[data-counter-name="charge"]')).toContainText("123456");
  await expect(rows.locator('[data-counter-name="counter 19"]')).toContainText("19");
  const folder = process.env.MTG_TABLETOP_EVIDENCE_DIR;
  if (folder) await page.screenshot({ path: folder + "/" + info.project.name + "-dense-counters.png", animations: "disabled" });
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T08 ten attachments stay individually reachable from the host, pile and gallery", async ({ page }) => {
  await quietTable(page);
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  const host = { id: "A3", cid: "7e00b0cd", n: "Sram, Senior Edificer", t: "Legendary Creature", p: 9, q: 9 };
  const attached = [
    ["354affb3", "Hyena Umbra"], ["088a1f56", "Maul of the Skyclaves"], ["c1624d10", "Goldvein Pick"],
    ["a02e1ca7", "Fireshrieker"], ["81a51328", "Spirit Mantle"], ["d6b2c998", "Mask of Memory"],
    ["8b27326f", "Shadowspear"], ["c8b143ad", "Swiftfoot Boots"], ["cde26d69", "Leonin Scimitar"],
    ["e5e04968", "Angelic Gift"],
  ].map(([cid, n], i) => ({ id: "A" + (30+i), cid, n, at: host.id,
    ...(i === 7 && { m: "{2}", o: "Equipped creature has hexproof and haste.\nEquip {1}" }),
    t: [0,4,9].includes(i) ? "Enchantment — Aura" : "Artifact — Equipment" }));
  await page.route("**/api/v1/cards/*/image?**", route => {
    if (process.env.MTG_LOCAL_AI_LIVE === "1") return route.continue();
    const id = new URL(route.request().url()).pathname.split("/").at(-2);
    const i = attached.findIndex(card => card.cid === id) + 1;
    return route.fulfill({ contentType: "image/svg+xml", body: `<svg xmlns="http://www.w3.org/2000/svg" width="264" height="369">
      <rect width="264" height="369" rx="12" fill="#202123"/><rect x="10" y="10" width="244" height="349" rx="11" fill="#d6ccae"/>
      <rect x="20" y="40" width="224" height="165" rx="4" fill="hsl(${i * 30 + 150},29%,32%)"/>
      <text x="132" y="156" text-anchor="middle" fill="white" font-size="96">${i + 1}</text></svg>` });
  });
  fixture.setDefinitions([host, ...attached]);
  await fixture.publish(null, "active", [], [host, ...attached]);
  const field = page.getByTestId("meridian-field");
  await expect(field).toHaveAttribute("data-field-renderer", "webgl", { timeout: 50000 });
  const pile = field.locator('[data-attachment-placement="side"]');
  const fan = field.locator("[data-attachment-fan]");
  const creature = field.locator('[data-scene-key="A3"]');
  const point = async (el: typeof pile, fraction = .5, steps = 1) => {
    const bounds = (await el.boundingBox())!;
    await page.mouse.move(bounds.x + bounds.width * fraction, bounds.y + bounds.height / 2, { steps });
  };
  await point(creature);
  await expect(fan).toHaveAccessibleName("Attached to " + host.n);
  await expect(fan.getByRole("button")).toHaveCount(10);
  await expect(fan.getByRole("button").last()).toBeInViewport({ratio: .98});
  const right = (await pile.boundingBox())!.x;
  const boots = fan.getByRole("button", { name: "Swiftfoot Boots" });
  expect((await boots.boundingBox())!.x).toBeGreaterThan(right);
  await point(boots, .5, 12);
  await expect(fan).toBeVisible();
  const evidence = process.env.MTG_TABLETOP_EVIDENCE_DIR;
  await expect.poll(() => fan.locator("img").evaluateAll(images => images.filter(image => (image as HTMLImageElement).naturalWidth).length)).toBe(10);
  if (evidence) await page.screenshot({ path: evidence + "/attachment-fan.png", animations: "disabled" });
  await boots.click();
  const pinned = page.getByTestId("pinned-permanent");
  await expect(pinned).toContainText("Swiftfoot Boots");
  await expect(pinned).toContainText("hexproof and haste");
  await expect(pinned).toContainText("Attached to " + host.n);
  await expect(pinned.getByRole("button", { name: "Unpin card" })).toContainText("Pinned");
  await expect(pinned).not.toContainText("×");
  if (evidence) await page.screenshot({ path: evidence + "/attachment-pin.png", animations: "disabled" });
  await page.keyboard.press("Escape");
  await expect(pinned).toHaveCount(0);
  await point(pile, .82);
  await expect(fan).toBeVisible();
  await pile.press("Enter");
  const panel = page.getByRole("dialog", { name: "Attached to " + host.n });
  await expect(panel.getByRole("button", { name: "Maul of the Skyclaves" })).toBeVisible();
  await expect(panel.locator("[data-attachment-select]")).toHaveCount(10);
  if (evidence) await page.screenshot({ path: evidence + "/attachment-gallery.png", animations: "disabled" });
  await panel.getByRole("button", { name: "Maul of the Skyclaves" }).click();
  await expect(pinned).toContainText("Maul of the Skyclaves");
  await pinned.getByRole("button", { name: "Unpin card" }).click();
  await expect(pinned).toHaveCount(0);
  await fixture.publish(null, "active", [], [host, attached[0]]);
  await expect(fan).toHaveCount(0);
  await expect(panel).toHaveCount(0);
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T08 equipping onto a pile carries the actual print even when a land tapped", async ({ page }) => {
  await page.clock.install();
  await quietTable(page);
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  const host = { id: "A3", n: "Host creature", t: "Creature", p: 2, q: 2 };
  const still = { id: "A4", n: "Hyena Umbra", t: "Enchantment — Aura", at: "A3" };
  const moving = { id: "A8", n: "Goldvein Pick", t: "Artifact — Equipment" };
  const land = { id: "A9", n: "Plains", t: "Basic Land — Plains" };
  await fixture.publish(null, "active", [], [host, still, moving, land]);
  const field = page.getByTestId("meridian-field");
  await expect(field).toHaveAttribute("data-field-renderer", "webgl", { timeout: 50000 });
  const loose = (await field.locator('[data-card-ref="A8"]').boundingBox())!;
  const pile = (await field.locator('[data-attachment-placement="side"]').boundingBox())!;
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 5_000));
  try {
    fixture.showMotionEvents([]);
    const equipped = [host, still, { ...moving, at: "A3" }, { ...land, tap: 1 }];
    await fixture.publish(null, "active", [], equipped);
    await page.clock.runFor(340);
    const inFlight = field.locator('[data-attachment-moving="A8"]');
    await expect(inFlight).toHaveCount(1);
    const x = (await inFlight.boundingBox())!.x;
    expect(x).toBeGreaterThan(Math.min(pile.x, loose.x));
    expect(x).toBeLessThan(Math.max(pile.x, loose.x));
    await expect(field.locator('[data-card-ref="A4"]')).toHaveCount(1);
    fixture.showMotionEvents([]);
    await fixture.publish(null, "active", [], equipped);
    await page.clock.runFor(80);
    await expect(inFlight).toHaveCount(1);
    await page.clock.runFor(900);
    await expect(inFlight).toHaveCount(0);
    await expect(field.locator('[data-attachment-refs~="A8"][data-attachment-refs~="A4"]')).toHaveCount(1);
  } finally {
    await page.clock.resume();
  }
});

test("@browser-lifecycle @T08 lays out and inspects equipment and linked exile on the Meridian field", async ({ page }) => {
  await quietTable(page);
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  const equip = { id: "A8", n: "Nettlecyst", t: "Artifact — Equipment", at: "A3" };
  const creature = { id: "A3", n: "Host creature", t: "Creature", p: 2, q: 2, linked_exile: ["B20"] };
  const revealed = { id: "B20", n: "Linked public card", t: "Artifact" };
  const hidden = { id: "B21", n: "?", fd: 1 };
  await fixture.publish(null, "active", [], [creature, equip], [], [], { lib_n: 32, gy: [], ex: [revealed, hidden] });
  const canvas = page.getByTestId("meridian-field").locator("[data-field-paint] canvas:not([data-terrain-bridge])");
  await expect(canvas).toBeVisible({timeout: 55000});
  await expect.poll(() => canvas.evaluate(node => (node as HTMLCanvasElement).width)).toBeGreaterThan(700);
  const battlefield = page.getByTestId("own-battlefield");
  const host = battlefield.locator('[data-scene-key="A3"]');
  const side = battlefield.locator('[data-attachment-placement="side"]');
  const under = battlefield.locator('[data-attachment-placement="under"]');
  await host.focus();
  await expect(host).toHaveAttribute("data-projected-focus", "");
  await expect(host).toHaveCSS("outline-style", "none");
  await expect(page.locator("[data-focus-ring] path")).toHaveAttribute("d", /M.*Q.*Q.*Q.*Q/);
  await host.blur();
  await expect(side).toHaveAccessibleName("Inspect Nettlecyst, attached to Host creature");
  await expect(under).toHaveAccessibleName("Inspect Linked public card, in exile, linked to Host creature");
  await expect(battlefield.locator('[data-card-ref="B21"]')).toHaveCount(0);
  await expect(battlefield.locator('[data-card-ref="A8"]')).toHaveCount(1);
  const [base, right, below] = (await Promise.all([host, side, under].map(card => card.boundingBox())))!;
  expect(right!.x).toBeGreaterThan(base!.x + base!.width * .5);
  expect(right!.height).toBeGreaterThan(28);
  expect(below!.y + below!.height).toBeGreaterThan(base!.y + base!.height + 5);
  const viewer = page.getByRole("region", { name: "Card viewer", exact: true });
  await page.mouse.move(right!.x + right!.width * .75, right!.y + right!.height * .5);
  await expect(viewer.locator("[data-related-kind][data-current]").getByText("Nettlecyst", { exact: true })).toBeVisible();
  await page.mouse.move(below!.x + below!.width * .5, below!.y + below!.height - 5);
  await expect(viewer.locator("[data-related-kind][data-current]").getByText("Linked public card", { exact: true })).toBeVisible();
  await fixture.publish(null, "active", [], [{ ...creature, linked_exile: [] }, { ...equip, at: "" }], [], [], {
    lib_n: 32, gy: [], ex: [{ ...revealed, n: "?", fd: 1 }, hidden],
  });
  await expect(side).toHaveCount(0);
  await expect(under).toHaveCount(0);
  await expect(viewer.locator("[data-related-kind][data-current]").getByText("Linked public card", { exact: true })).toBeHidden();
  await expect(battlefield.getByRole("button", { name: "Inspect Nettlecyst" })).toBeVisible();
});

test("@browser-lifecycle @T35 reads a host, its attachments and linked exile together with scroll and face-down privacy", async ({ page }) => {
  await quietTable(page);
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  const creature = { id: "A3", n: "Host creature", t: "Creature", o: "Vigilance", p: 2, q: 2, linked_exile: ["B20", "B21"] };
  const equipment = { id: "A8", n: "Shield", t: "Artifact — Equipment", o: "Equipped creature has vigilance.", at: "A3" };
  const aura = { id: "B9", n: "Binding", t: "Enchantment — Aura", o: "Enchant creature", at: "A3" };
  const extras = Array.from({ length: 6 }, (_, index) => ({
    id: "A" + (30 + index), n: "Enchantment " + (index + 1), t: "Enchantment — Aura", at: "A3",
    o: "Enchant creature / Whenever enchanted creature attacks, draw a card.",
  }));
  const cloak = { id: "B22", n: "?", fd: 1, t: "Creature", p: 2, q: 2, k: ["Ward {2}"],
    o: "This withheld Oracle text must stay hidden." };
  const zones = { lib_n: 30, gy: [], ex: [
    { id: "B20", n: "Linked public card", t: "Instant", o: "Draw two cards." },
    { id: "B21", n: "?", fd: 1, o: "This linked face-down text must stay hidden." },
  ] };
  await fixture.publish(null, "active", [], [creature, equipment, ...extras], [aura, cloak], [], zones);
  const host = page.getByTestId("own-battlefield").getByRole("button", { name: "Inspect Host creature" });
  const viewer = page.getByRole("region", { name: "Card viewer", exact: true });
  await viewer.getByLabel("Card viewer contents").selectOption("both");
  await host.focus();
  const list = viewer.getByRole("region", { name: "Related cards" });
  await expect(list.getByText("Host creature", { exact: true })).toBeVisible();
  await expect(list.getByText("Equipped creature has vigilance.", { exact: true })).toBeVisible();
  await expect(list.locator('[data-related-kind="aura"]').getByText("Binding", { exact: true })).toBeVisible();
  await expect(list.locator('[data-related-kind="exile"]').getByText("Draw two cards.", { exact: true })).toBeAttached();
  await expect(list.getByText("Identity hidden", { exact: true })).toBeAttached();
  await expect(list.getByText(/This .*text must stay hidden/)).toHaveCount(0);
  const links = list.getByRole("group", { name: "Jump to related cards" });
  await expect(links.getByRole("button", {name:/^Jump to /})).toHaveCount(11);
  await expect(links.locator("[data-primary-ref]")).toHaveAttribute("data-primary-ref", "A3");
  await links.getByRole("button", { name: "Jump to Shield", exact: true }).click();
  await expect(links.locator("[data-primary-ref]")).toHaveAttribute("data-primary-ref", "A8");
  const hostShortcut = links.getByRole("button", { name: "Jump to Host creature", exact: true });
  const thumbnail = hostShortcut.locator('div[aria-hidden="true"]');
  const initialWidth = (await thumbnail.boundingBox())!.width;
  const hitWidth = (await hostShortcut.boundingBox())!.width;
  const {settings} = await openCardSizing(page);
  await settings.getByRole("slider", { name: "Card size" }).fill("65");
  await expect.poll(async () => (await thumbnail.boundingBox())!.width).toBeLessThan(initialWidth * .8);
  expect((await hostShortcut.boundingBox())!.width).toBe(hitWidth);
  await settings.getByRole("button", { name: "Reset sizes" }).click();
  await settings.getByRole("slider", { name: "Card size" }).press("Escape");
  await page.getByTestId("open-game-menu").press("Enter");
  await links.getByRole("button", { name: "Jump to Linked public card", exact: true }).click();
  await expect(list.getByText("Draw two cards.", { exact: true })).toBeInViewport();
  await links.getByRole("button", { name: "Jump to Host creature", exact: true }).click();
  await list.focus();
  await expect(list.getByText("Host creature", { exact: true })).toBeVisible();
  await list.hover();
  await page.mouse.wheel(0, 650);
  await expect.poll(() => list.evaluate(node => node.scrollTop)).toBeGreaterThan(0);
  const contents = viewer.getByRole("combobox", { name: "Card viewer contents" });
  await contents.selectOption("text");
  await expect(list.locator("img")).toHaveCount(0);
  await links.getByRole("button", { name: "Jump to Linked public card", exact: true }).click();
  await expect(list.getByText("Draw two cards.", { exact: true })).toBeInViewport();
  await contents.selectOption("both");

  await page.getByTestId("battlefield-B").getByRole("button", { name: "Inspect Face-down card" }).focus();
  const concealed = viewer.getByRole("region", { name: "Face-down card details" });
  await expect(concealed.locator('[data-current-stats="2/2"]')).toBeVisible();
  await expect(concealed.getByText("Identity hidden", { exact: true })).toBeVisible();
  const back = concealed.locator("img");
  await expect(back).toHaveCount(1);
  await expect(back).toHaveAttribute("src", /^data:image\/png;base64,/);
  await expect(concealed.getByText(/withheld Oracle/)).toHaveCount(0);

  await host.focus();
  await fixture.publish(null, "active", [], [{ ...creature, linked_exile: [] }, equipment], [cloak], [], { ...zones, ex: [] });
  await expect(list.getByText("Shield", { exact: true })).toBeVisible();
  await expect(list.getByText("Binding", { exact: true })).toHaveCount(0);
  await expect(list.getByText("Linked public card", { exact: true })).toHaveCount(0);
});

async function captureChoiceDock(page: Page, label: string) {
  const evidence = process.env.MTG_TABLETOP_EVIDENCE_DIR;
  if (evidence) await page.screenshot({ path: evidence + "/" + label + ".png", animations: "disabled" });
}

for(const [kind,count] of [["scry",1],["scry",3],["surveil",1],["surveil",3]] as const){
  test("@T24 @T25 orders "+count+" private cards for "+kind+" at phone and desktop sizes",async({page},info)=>{
    await page.setViewportSize({width:390,height:844});
    const fixture=await table(page,{autoPass:false},"A","/tabletop");
    const other=kind==="scry"?"bottom":"graveyard";
    const cards=lookedAtCards.slice(0,count).map((card,i)=>({...card,n:i===2?"Arcade":"Lantern",
      ...(count===1?{t:"Creature",p:1,q:3,k:["Flying"],o:"Flying\nWhenever you cast a spell, draw a card."}
        :{o:"An authorized fixture card."})}));
    const choice=modal("assign-"+kind,[{name:"cards",label:"Cards",control:"ordered_partition",required:true,
      options:cards.map(({id,n})=>({label:n,value:id})),partitions:{
        top:{label:"Top of library",order:"top_to_bottom"},
        [other]:{label:kind==="scry"?"Bottom of library":"Graveyard",order:kind==="scry"?"bottom_to_top":"graveyard_top_to_bottom"}
      }
    }],kind);
    choice.ctx={...choice.ctx,preview_cards:cards};
    await fixture.publish(choice);
    const form=page.getByTestId("contextual-decision");
    if(count===1){
      await expect(form.locator("[data-testid=card-inspector]")).toContainText("Lantern");
      await expect(form.getByRole("button",{name:"Top",exact:true})).toBeInViewport();
      await page.setViewportSize({width:1366,height:768});
      await expect(page.getByTestId("adaptive-decision")).toContainText("Choose a destination");
      const inspect=form.getByTestId("card-inspector");
      await expect.poll(()=>inspect.evaluate(n=>{
        const art=n.querySelector(".inspector-art")!.getBoundingClientRect();
        const rules=n.querySelector(".inspector-text")!.getBoundingClientRect();
        return art.width>0 && art.right<=rules.left && n.scrollHeight<=n.clientHeight+1;
      })).toBe(true);
      await expect(inspect.getByText("Flying",{exact:true})).toHaveCount(1);
      await expect(inspect).toContainText("Whenever you cast a spell, draw a card.");
      const full=inspect.getByRole("button",{name:"Full Oracle text"});
      await full.click();
      await expect(inspect.getByRole("button",{name:"Condense keywords"})).toHaveAttribute("aria-expanded","true");
      expect(fixture.commands).toHaveLength(0);
      await form.getByRole("button",{name:kind==="scry"?"Bottom":"Graveyard",exact:true}).press("Enter");
      await expect.poll(()=>fixture.commands.map(c=>c.choices)).toEqual([{cards:{top:[],[other]:["A17"]}}]);
      return;
    }
    const rows=form.locator("[data-pile-card]");
    await expect(rows).toHaveCount(3);
    const action=form.getByTestId("submit-choice");
    await expect(action).toBeInViewport({ratio:1});
    const dest=form.getByTestId("choice-cards-A18");
    await dest.focus();
    await dest.selectOption(other);
    await expect(dest).toBeFocused();
    await expect(form.locator(".np-pile").last().locator("[data-pile-card]")).toHaveCount(1);
    await form.getByTestId("choice-cards-A17").selectOption(other);
    const raise=form.locator('[data-pile-card="A17"] [data-pile-action="up"]');
    await raise.press("Enter");
    const sequence=()=>form.locator(".np-pile").last().locator("[data-pile-card]").evaluateAll(els=>els.map(e=>e.getAttribute("data-pile-card")));
    await expect.poll(sequence).toEqual(["A17","A18"]);
    await page.setViewportSize({width:1920,height:1080});
    await expect(form.getByText("Next draw",{exact:true})).toHaveCount(1);
    await expect.poll(sequence).toEqual(["A17","A18"]);
    await expect(form.locator('[data-pile-card="A19"]')).toContainText("Next draw");
    expect(fixture.commands).toHaveLength(0);
    await action.press("Enter");
    await expect.poll(()=>fixture.commands.map(c=>c.choices)).toEqual([{cards:{top:["A19"],[other]:["A17","A18"]}}]);
  });
}

test("@T09 Meridian explains the authorized tutor filter and where a card will go", async ({page}) => {
  await page.setViewportSize({width:1366,height:768});
  const fixture=await table(page,{autoPass:false},"A","/tabletop");
  const cards=[{id:"A42",n:"Sol Ring",t:"Artifact"},{id:"A43",n:"Arcane Signet",t:"Artifact"}];
  const choice=modal("filtered-top",[{name:"search_cards",control:"refs",label:"Search results",minimum:0,maximum:1,
    options:cards.map(card=>({value:card.id,label:card.n}))}],"search");
  choice.kind="semantic.search";
  choice.ctx={...choice.ctx,preview_cards:cards,presentation:{source:"Enlightened Tutor",title:"Choose cards from the search"},
    search_spec:{destination:"library_top",reveal:true,selector:{types_any:["artifact","enchantment"]}}};
  await fixture.publish(choice);
  const form=page.getByTestId("contextual-decision");
  await expect(form.getByRole("heading",{name:"Choose up to one artifact or enchantment card"})).toBeVisible();
  await expect(form.getByText("Reveal it and put it on top of your library.")).toBeVisible();
  await expect(form.getByTestId("submit-choice")).toHaveText("Find no card");
  await expect(form.getByTestId("submit-choice")).toHaveAttribute("data-empty-search","true");
  await form.getByTestId("choice-search_cards-A42").click();
  await expect(form.getByTestId("submit-choice")).not.toHaveAttribute("data-empty-search","true");
  await expect(form.getByTestId("submit-choice")).toHaveText("Reveal and put on top");
  expect(fixture.commands).toHaveLength(0);
});

test("@T09 @T35 Meridian search identifies placement and keeps full keyword text on request",async({page})=>{
  await page.setViewportSize({width:1366,height:768});
  const fixture=await table(page,{autoPass:false},"A","/tabletop");
  const cards=[{id:"A120",n:"Amber Guard",t:"Creature",o:"Flying, vigilance / Ward {2} / Draw a card.",k:["Flying","Vigilance","Ward"]},
    {id:"A121",n:"Another guard with an unusually long name // Other face of the guard",t:"Land"}];
  const send=async(id:string,reveal:boolean,required:boolean)=>{
    const decision=modal(id,[{name:"search_cards",control:"refs",label:"Search results",minimum:required?1:0,maximum:1,
      options:cards.map(card=>({value:card.id,label:card.n}))}],"search_library");
    decision.kind="semantic.search";
    decision.ctx={...decision.ctx,search_spec:{destination:"library_top",reveal},
      presentation:{title:"Choose cards from the search"},preview_cards:cards};
    await fixture.publish(decision);
  };
  await send("need-card",false,true);
  const form=page.getByTestId("contextual-decision");
  const submit=form.getByTestId("submit-choice");
  await expect(submit).toBeDisabled();
  await expect(submit).toHaveText("Put on top");
  const preview = form.getByRole("button",{name:"Preview", exact:true});
  if (await preview.isVisible()) await preview.press("Enter");
  await expect(form.getByLabel("Current abilities")).toContainText("Flying");
  const rules=form.getByLabel("Oracle text",{exact:true});
  await expect(rules).not.toContainText("Flying");
  await expect(rules).toContainText("Ward");
  await expect(rules).toContainText("Draw a card.");
  await form.getByRole("button",{name:"Full Oracle text"}).press("Enter");
  await expect(rules).toContainText("Flying, vigilance");
  const back = form.getByRole("button",{name:"Back to cards", exact:true});
  if (await back.isVisible()) await back.press("Enter");
  await form.getByTestId("choice-search_cards-A120").press("Enter");
  await expect(submit).toBeEnabled();
  await send("optional-card",true,false);
  await expect(submit).toHaveText("Find no card");
  await form.getByTestId("choice-search_cards-A120").press("Enter");
  await expect(submit).toHaveText("Reveal and put on top");
  expect(fixture.commands).toHaveLength(0);
  await submit.press("Enter");
  await expect.poll(()=>fixture.commands.map(c=>c.choices)).toEqual([{search_cards:["A120"]}]);
});

test("@T09 @T24 @T31 Meridian searches a full library and retains the exact filtered copy",async({page},info)=>{
  test.setTimeout(80000);
  const fixture=await table(page,{autoPass:false},"A","/tabletop");
  const cards=Array.from({length:91},(_,i)=>({id:"private-"+i,n:i===13||i===62?"River Gate":i===2?"Lantern of the Sun // Lantern of the Longest Night":"Offer "+(i+1),t:"Land",mv:0,colors:[]}));
  const search=(blocked=false)=>{
    const decision=modal("library-crosscheck",[{name:"search_cards",label:"Search results",control:"refs",minimum:0,maximum:1,
      options:cards.map(({id,n},i)=>({value:id,label:n,available:!blocked||i!==62})),
      legal_refs:cards.filter((_,i)=>!blocked||i!==62).map(row=>row.id)}],"search_library");
    decision.kind="semantic.search";
    decision.ctx={...decision.ctx,preview_cards:cards,presentation:{title:"Find a land",accept:"Put onto battlefield"}};
    return decision;
  };
  await page.setViewportSize({width:1366,height:768});
  await fixture.publish(search());
  const panel=page.getByTestId("adaptive-decision");
  const grid=panel.locator(".card-choice-options");
  const filter=panel.getByRole("searchbox",{name:"Filter cards by name"});
  const target=panel.getByTestId("choice-search_cards-private-62");
  const first=panel.getByTestId("choice-search_cards-private-13");
  const confirm=panel.getByTestId("submit-choice");
  await expect(grid.locator("button")).toHaveCount(91);
  await expect(grid).toHaveAttribute("data-grid-mode","list");
  const measurements=[];
  for(const [width,height] of [[1366,768],[1920,1080],[2560,1600],[3840,2160],[390,844],[360,740]]){
    await page.setViewportSize({width,height});
    await page.waitForTimeout(245);
    await expect(confirm).toBeInViewport({ratio:.99});
    const bounds=await grid.evaluate(g=>{
      const box=g.getBoundingClientRect();
      const buttons=Array.from(g.querySelectorAll('button'));
      const full=buttons.filter(b=>{
        const r=b.getBoundingClientRect();
        return r.width>0 && r.top>=box.top-.5&&r.bottom<=box.bottom+.5;
      }).length;
      const out=buttons.filter(b=>b.scrollHeight>b.clientHeight+2||b.scrollWidth>b.clientWidth+2).length;
      return {full,out,height:box.height,width:box.width,columns:getComputedStyle(g).gridTemplateColumns.split(" ").length};
    });
    console.log("Library rows",width,height,bounds.full,bounds.columns,bounds.out);
    measurements.push({width,height,...bounds});
    expect(bounds.full).toBeGreaterThanOrEqual(width<700?12:30);
    expect(bounds.out).toBe(0);
  }
  await filter.fill("River Gate");
  await expect(grid.locator("button")).toHaveCount(2);
  await filter.press("ArrowDown");
  await expect(first).toBeFocused();
  await first.press("ArrowRight");
  await expect(target).toBeFocused();
  await target.press("Space");
  await expect(target).toHaveAttribute("aria-pressed","true");
  await first.focus();
  await expect(panel.locator(".np-picked")).toHaveText("River Gate · Copy 2");
  await filter.fill("completely different");
  await filter.press("Enter");
  await expect(grid.locator("button[data-result]")).toHaveCount(0);
  await expect(panel.locator(".np-picked")).toContainText("Copy 2");
  await panel.locator(".np-picked").press("Enter");
  await expect(target).toBeFocused();
  await expect(target).toBeInViewport();
  await panel.getByRole("button",{name:"Show battlefield"}).click();
  await panel.getByRole("button",{name:"Return to choice"}).press("Enter");
  await expect(target).toHaveAttribute("aria-pressed","true");
  await page.setViewportSize({width:1366,height:768});
  await panel.getByRole("button",{name:"Cards",exact:true}).click();
  await expect(target).toHaveAttribute("aria-pressed","true");
  await fixture.publish(search(true));
  await expect(target).toBeDisabled();
  await expect(target).toHaveAccessibleName(/Unavailable card/);
  await expect(panel.locator(".np-picked")).toHaveCount(0);
  expect(fixture.commands).toHaveLength(0);
  await first.press("Space");
  await confirm.press("Enter");
  await expect.poll(()=>fixture.commands.map(c=>c.choices)).toEqual([{search_cards:["private-13"]}]);
  await info.attach("selection-fit",{contentType:"application/json",body:JSON.stringify(measurements)});
});

test("@browser-lifecycle @T09 overlays a deck search on the right and preserves a draft on collapse", async ({ page }) => {
  await quietTable(page);
  await page.emulateMedia({ reducedMotion: "reduce" });
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, {}, "A", "/tabletop");
  await fixture.publish(null);
  const field = page.getByTestId("meridian-field");
  const before = (await field.boundingBox())!;
  const rail = page.getByRole("complementary", { name: "Card viewer, stack and activity" });
  const baseWidth = (await rail.boundingBox())!.width;
  const cards = Array.from({ length: 16 }, (_, index) => ({ id: "option-" + index, n: "Land " + (index + 1), t: "Land" }));
  const search = modal("dock-search", [{
    name: "search_cards", label: "Search results", control: "refs", minimum: 0, maximum: 1,
    options: cards.map(({ id, n }) => ({ value: id, label: n })),
  }], "search_library");
  search.kind = "semantic.search";
  search.ctx = { ...search.ctx, preview_cards: cards, presentation: { title: "Find a land", accept: "Put onto battlefield" } };
  await fixture.publish(search);
  const dock = page.getByTestId("adaptive-decision");
  await expect(dock).toHaveAttribute("data-decision-presentation", "wide-dock");
  await expect(page.locator("dialog:modal")).toHaveCount(0);
  const surface = dock.locator(".adaptive-decision-surface");
  const board = (await surface.boundingBox())!;
  expect(board.width).toBeGreaterThan(baseWidth * 2);
  expect(board.width).toBeLessThan(baseWidth * 3);
  expect(board.x + board.width).toBeCloseTo(1366, 0);
  expect(await field.boundingBox()).toEqual(before);
  await expect(surface.locator(".card-choice-options > .card-choice-button")).toHaveCount(cards.length);
  await expect.poll(() => surface.locator(".card-choice-options").evaluate(grid => grid.scrollHeight - grid.clientHeight)).toBeLessThanOrEqual(2);
  const pick = surface.getByTestId("choice-search_cards-option-1");
  await pick.click();
  await expect(pick).toHaveAttribute("aria-pressed", "true");
  await dock.getByRole("button", { name: "Show battlefield" }).click();
  await expect(dock).toHaveAttribute("data-decision-presentation", "collapsed-dock");
  await expect(rail).toBeVisible();
  await expect(pick).toBeHidden();
  expect(await field.boundingBox()).toEqual(before);
  await dock.getByRole("button", { name: "Return to choice" }).click();
  await expect(pick).toHaveAttribute("aria-pressed", "true");
  await captureChoiceDock(page, "wide-choice-dock");
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-rules @T09 a rapid confirmation continues the moving spell from its painted pose", async ({ page }) => {
  await page.addInitScript(id => localStorage.setItem("np:tabletop:v1:" + id, JSON.stringify({ scene: false })), guestId);
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const card = { id: "A08", cid: "0000afee", n: "Carrion Feeder", t: "Creature" };
  await fixture.publish({ id: "cast", kind: "priority", actor: "A", sim: 0, allow: ["cast", "pass"], cap: "cast", ctx: {},
    legal_actions: [{ id: "pass", action: "pass" }, { id: "cast:A08", action: "cast", card: card.id, from: "hand" }] },
    "active", [], [], [], [card]);
  // Pause the pilot's lift before the response so the initial public pose
  // can be measured independently of the speed of the test machine.
  await page.evaluate(() => {
    new MutationObserver(() => {
      const preview = document.querySelector("[data-hand-departure=A08]");
      const lift = preview?.getAnimations()[0];
      if (lift && lift.playState !== "paused") { lift.pause(); lift.currentTime = 180; }
      const spell = document.querySelector("[data-tableau-ref=S2]");
      if (!spell || document.body.dataset.castOrigin) return;
      const r = spell.getBoundingClientRect();
      document.body.dataset.castOrigin = JSON.stringify([r.x, r.y]);
    }).observe(document.body, { childList: true, subtree: true });
  });
  await page.locator("[data-fan-entry=A08]").press("Enter");
  const pending = page.locator("[data-hand-departure=A08]");
  await expect(pending).toBeVisible();
  const lift = (await pending.boundingBox())!;
  fixture.showMotionEvents([{ id: 1, c: "stack.cast", pub: true, a: "A", motion: { v: 1, kind: "stack", ref: "S2" } }]);
  await fixture.publish(null, "active", [{ ...card, id: "S2", kind: "spell", ctl: "A", trace: { origin: "hand" } }], [], [], []);
  await expect(page.locator("body")).toHaveAttribute("data-cast-origin", /.+/);
  const [x, y] = JSON.parse((await page.locator("body").getAttribute("data-cast-origin"))!);
  expect(Math.hypot(x - lift.x, y - lift.y)).toBeLessThan(2);
  await expect(pending).toHaveCount(0);
  await expect(page.locator("[data-tableau-ref=S2]")).not.toHaveAttribute("data-flight-ref");
  expect(fixture.commands).toHaveLength(1);
});

test("@browser-rules @T09 returns a pending spell to hand on cancel or rejection", async ({ page }) => {
  await page.addInitScript(id => localStorage.setItem("np:tabletop:v1:" + id, JSON.stringify({ scene: false })), guestId);
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false, autoMana: false }, "A", "/tabletop");
  const spell = { id: "A17", n: "Murder", cid: "murder", t: "Instant" };
  const creature = { id: "B20", n: "Target creature", t: "Creature", p: 2, q: 2 };
  await fixture.publish({ id: "cancel-cast", kind: "priority", actor: "A", sim: 0, allow: ["cast", "pass"],
    cap: "cap:cancel", ctx: {}, legal_actions: [
      { id: "cast:A17", action: "cast", card: "A17", label: "Cast Murder",
        form: { v: 1, fields: [{ name: "targets", label: "Targets", control: "targets", required: true,
          schema: { groups: [{ id: "creature", label: "Target creature", min: 1, max: 1, legal_refs: ["B20"] }] } }] } },
      { id: "pass", action: "pass" },
    ] }, "active", [], [], [creature], [spell]);
  const face = page.locator("[data-fan-face=A17]");
  const slot = page.locator("[data-fan-entry=A17]");
  const preview = page.locator("[data-hand-departure=A17]");
  const dock = page.getByTestId("adaptive-decision");
  const viewer = page.getByRole("region", { name: "Card viewer", exact: true });
  const unpin = viewer.getByRole("button", { name: "Unpin card", exact: true });
  const target = page.getByTestId("battlefield-B").getByRole("button", { name: "Inspect Target creature" });
  await target.focus();
  await viewer.getByRole("button", { name: "Pin card", exact: true }).click();
  await expect(unpin).toBeVisible();
  await slot.press("Enter");
  await expect(preview).toBeVisible();
  await expect(preview).toHaveCSS("z-index", "8");
  await expect(face).toHaveCSS("opacity", "0");
  await dock.getByRole("button", { name: "Cancel", exact: true }).click();
  await expect(preview).toHaveCount(0);
  await expect(face).toHaveCSS("opacity", "1");
  expect(fixture.commands).toHaveLength(0);
  await expect(unpin).toBeVisible();

  await page.route("**/games/*/commands", route => {
    const command = route.request().postDataJSON() as CommandEnvelope;
    return route.fulfill({ json: { receipt: {
      ok: false, code: "stale_action", summary: "Expired", game_id: gameId, command_id: command.command_id,
      decision_id: command.decision_id, state_revision: 1, state_changed: false, event_ids: [], replayed: false,
    } } });
  }, { times: 1 });
  await slot.press("Enter");
  await expect(preview).toBeVisible();
  await page.getByTestId("battlefield-B").getByRole("button", { name: "Inspect Target creature" }).click();
  await dock.getByTestId("submit-choice").click();
  await expect(preview).toHaveCount(0);
  await expect(face).toHaveCSS("opacity", "1");
  await expect(page.locator("[data-tableau-ref]")).toHaveCount(0);
  await expect(unpin).toBeVisible();
  await slot.press("Enter");
  await target.click();
  await expect(unpin).toBeVisible();
  await dock.getByTestId("submit-choice").click();
  await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["cast:A17"]);
  await expect(unpin).toHaveCount(0);
});

test("@browser-rules @T09 aims a spell from hand and hands the arrow to the committed stack item", async ({ page }) => {
  test.slow();
  await page.setViewportSize({ width: 1366, height: 768 });
  const fixture = await table(page, { autoPass: false, autoMana: false }, "A", "/tabletop");
  const spell = { id: "A17", n: "Murder", cid: "murder", t: "Instant", o: "Destroy target creature." };
  const creature = { id: "B20", n: "Target creature", t: "Creature", p: 2, q: 2 };
  const offer: Decision = { id: "cast-with-target", kind: "priority", actor: "A", sim: 0, allow: ["cast", "pass"],
    cap: "cap:cast-with-target", ctx: {}, legal_actions: [
      { id: "cast:A17", action: "cast", card: "A17", label: "Cast Murder",
        form: { v: 1, fields: [{ name: "targets", label: "Targets", control: "targets", required: true,
          schema: { groups: [{ id: "creature", label: "Target creature", min: 1, max: 1, legal_refs: ["B20"] }] } }] } },
      { id: "pass", action: "pass" },
    ] };
  await fixture.publish(offer, "active", [], [], [creature], [spell]);
  const field = page.getByTestId("meridian-field");
  await expect(field.locator("canvas")).toBeVisible();
  const hand = page.getByTestId("tabletop-hand");
  const cardInHand = hand.getByRole("button", { name: /Murder/ });
  await cardInHand.click();
  await expect(cardInHand).toHaveAttribute("data-latched", "true");
  expect(fixture.commands).toHaveLength(0);
  await cardInHand.click();
  const dock = page.getByTestId("adaptive-decision");
  await expect(dock).toHaveAttribute("data-decision-presentation", "inline");
  await expect(dock.getByText("Choose 1 target", { exact: true })).toBeVisible();
  await expect(dock.getByRole("button", { name: "Target 1 creature", exact: true })).toBeInViewport({ ratio: 1 });
  await expect(page.locator("dialog:modal")).toHaveCount(0);
  await dock.getByRole("button", { name: "Choose from list" }).click();
  await expect(dock).toHaveAttribute("data-decision-presentation", "wide-dock");
  await dock.getByRole("button", { name: "Show battlefield" }).click();
  await expect(dock).toHaveAttribute("data-decision-presentation", "inline");

  await expect(field.locator("[data-hand-departure=A17]")).toBeVisible();
  const victim = field.getByTestId("battlefield-B").getByRole("button", { name: "Inspect Target creature" });
  const box = (await victim.boundingBox())!;
  const arrow = page.getByTestId("target-arrow-layer");
  await expect(arrow).toHaveAttribute("data-source-ref", "A17");
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
  await expect(arrow).toHaveAttribute("data-arrow-count", "1");
  await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
  await expect(dock.getByText("1 selected", { exact: true })).toBeVisible();
  await expect(dock.getByRole("button", { name: "Cast spell", exact: true })).toBeInViewport({ ratio: 1 });
  await captureChoiceDock(page, "target-arrow-from-hand");
  expect(fixture.commands).toHaveLength(0);
  await expect(hand.getByRole("button", { name: /Murder/ })).toBeVisible();

  await page.evaluate(() => {
    document.documentElement.dataset.sawSpellFlight = "false";
    const observer = new MutationObserver(() => {
      if (!document.querySelector('[data-flight-ref="S12"], [data-tableau-ref="S12"]')) return;
      document.documentElement.dataset.sawSpellFlight = "true";
      observer.disconnect();
    });
    observer.observe(document.body, { childList: true, subtree: true });
  });
  // Keep the accepted cast and receipt in the same simulated window
  // while the software GPU is compiling its first frame.
  // Use one timestamp for both calls so software rendering between round trips
  // cannot move the clock past a deadline calculated inside the page.
  const pausedAt = Date.now();
  await page.clock.install({ time: pausedAt - 60_000 });
  await page.clock.pauseAt(pausedAt);
  await dock.getByTestId("submit-choice").press("Enter");
  await expect.poll(() => fixture.commands.length).toBe(1);
  expect(fixture.commands[0].choices).toEqual({ targets: { creature: ["B20"] } });
  await fixture.publish(null, "active", [{ ...spell, id: "S12", kind: "spell", ctl: "A", targets: ["B20"], trace: { origin: "hand" } }],
    [], [creature], []);
  await page.clock.runFor(64);
  await page.clock.resume();
  await expect(arrow).toHaveAttribute("data-source-ref", "S12");
  await expect(arrow).toHaveAttribute("data-arrow-count", "1");
  await expect(page.locator("html")).toHaveAttribute("data-saw-spell-flight", "true");
  await expect(page.locator('[data-flight-ref="S12"]')).toHaveCount(0);
  await expect(hand.getByRole("button", { name: /Murder/ })).toHaveCount(0);
  await expect(field.locator("[data-hand-departure]")).toHaveCount(0);
  await captureChoiceDock(page, "target-arrow-on-stack");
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

// One projected example per recognized pattern in nightly/loop_shortcut_assurance.py.
// The engine suite separately exercises consent and invalidation boundaries.
type LoopPlaybackCase = {
  family: string;
  kind: NonNullable<DetectedLoop["kind"]>;
  steps: [string, string];
  result: Partial<NonNullable<GameLifecycle["loop_result"]>>;
  first?: string;
};
const playbackCases: LoopPlaybackCase[] = [
  { family: "resolved-damage", kind: "damage", steps: ["Return the creature.", "Deal damage."],
    result: { playback: [{ seat: "B", starting_life: 40, repeats: 1 }, { seat: "C", starting_life: 39, repeats: 1 }] } },
  { family: "blink-and-return", kind: "mana", steps: ["Add {U}{U}.", "Untap the permanent."],
    result: { mana_playback: { seat: "A", gain: { U: 2 } }, life_playback: [{ seat: "B", starting_life: 40, delta: -1 }] },
    first: "Seat A gained 2" },
  { family: "token-production", kind: "tokens", steps: ["Copy the creature.", "Resolve the entry trigger."],
    result: { token_playback: { per_repeat: 1, refs: ["T1", "T2"] }, life_playback: [{ seat: "B", starting_life: 40, delta: -1 }] } },
  { family: "public-graveyard-recast", kind: "recast", steps: ["Sacrifice the creature.", "Cast from the graveyard."], result: {} },
  { family: "life-transfer", kind: "life", steps: ["Lose life.", "Gain life."],
    result: { life_playback: [{ seat: "B", starting_life: 40, delta: -2 }, { seat: "A", starting_life: 40, delta: 1 }] } },
  { family: "counter-token-production", kind: "counter_tokens", steps: ["Put a counter on the creature.", "Create a token."],
    result: { token_playback: { per_repeat: 1, refs: ["T1", "T2"] }, counter_playback: { target: "Test creature", counter: "+1/+1" } },
    first: "Test creature gained 1 +1/+1 counter" },
  { family: "extra-combat", kind: "combat", steps: ["Attack Seat B.", "Deal combat damage."],
    result: { life_playback: [{ seat: "B", starting_life: 40, delta: -3 }] } },
  { family: "mill-public-occurrence", kind: "mill", steps: ["Lose life.", "Mill two cards."],
    result: { mill_playback: { seat: "B", per_repeat: 2, starting_library: 10, starting_graveyard: 0, refs: ["M1", "M2", "M3", "M4"] },
      life_playback: [{ seat: "B", starting_life: 40, delta: -1 }] }, first: "Library 8" },
  { family: "sacrifice-token-replacement", kind: "sacrifice_tokens", steps: ["Sacrifice a token.", "Create a replacement token."], result: {} },
  { family: "draw-private-knowledge", kind: "draw", steps: ["Deal damage to Seat B.", "Draw a card."],
    result: { life_playback: [{ seat: "B", starting_life: 40, delta: -1 }] } },
  { family: "extra-turn-copy", kind: "extra_turns", steps: ["Copy the spell.", "Queue a turn."],
    result: { turn_playback: { seat: "A", per_repeat: 1 } }, first: "Seat A queued 1 extra turn" },
  { family: "known-top-turn-advance", kind: "extra_turns", steps: ["Begin the turn.", "Finish the turn."],
    result: { turn_playback: { seat: "A", per_repeat: 1, advances: true } }, first: "Seat A completed 1 extra turn" },
  { family: "queued-damage", kind: "damage", steps: ["Queue damage.", "Return the creature."], result: {} },
  { family: "mana-production", kind: "mana", steps: ["Add {G}.", "Resolve the untap ability."],
    result: { mana_playback: { seat: "A", gain: { G: 1 } } }, first: "Seat A gained" },
  { family: "counter-recharge", kind: "life", steps: ["Remove a counter.", "Resolve the recharge trigger."],
    result: { life_playback: [{ seat: "B", starting_life: 40, delta: -1 }, { seat: "A", starting_life: 40, delta: 1 }] } },
  { family: "bounce-recast", kind: "mana", steps: ["Return the creature.", "Resolve the other spell."],
    result: { mana_playback: { seat: "A", gain: { B: 3 } } }, first: "Seat A gained 3" },
  { family: "linked-spell-recast", kind: "mana", steps: ["Copy the spell.", "Resolve the linked copy."],
    result: { mana_playback: { seat: "A", gain: { C: 4 } } }, first: "Seat A gained 4" },
  { family: "token-spell-copy", kind: "tokens", steps: ["Copy the spell.", "Create a hasty token."],
    result: { token_playback: { per_repeat: 1, refs: ["T1", "T2"] } } },
];

async function playbackTable(page: Page) {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.clock.install();
  await page.addInitScript(id => localStorage.setItem("np:tabletop:v1:" + id, JSON.stringify({ scene: false })), guestId);
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  await fixture.publish(null, "active", [], [], []);
  await expect(page.locator("[data-meridian-activity-slot]")).toBeVisible();
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1000));
  return fixture;
}

for (const { family, kind, steps, result, first } of playbackCases) {
  test(`@T13 Meridian loop sequence shows ${family} in order`, async ({ page }) => {
    const fixture = await playbackTable(page);
    const id = "observed-" + kind;
    fixture.showLoop({ id, kind, proposer: "A", target: "B", revision: 1, max_repeats: 3, repeat_count: null,
      stage: "offer", held: [], responses: {}, steps: steps.map(description => ({ source: "", description })) });
    await expect(page.getByTestId("detected-loop")).toBeVisible();
    const rail = page.getByRole("region", { name: "Loop sequence" });
    const active = rail.locator('[aria-current="step"]');
    const banner = page.getByTestId("loop-playback");
    const plinth = (seat: string) => page.locator(`[data-meridian-plinth][data-player-ref="${seat}"] strong`);
    const cards = result.token_playback ? [
      { id: "A1", n: "Test creature", t: "Creature", p: 9, q: 9, ctr: { "+1/+1": 8 } },
      ...result.token_playback.refs.map(ref => ({ id: ref, n: ref, t: "Token Creature" })),
    ] : [];
    const gy = result.mill_playback?.refs.map(ref => ({ id: ref, n: ref, t: "Land" })) ?? [];
    fixture.showLoop(null, [], { id, completed: 2, selected: 3, reason: "Requested stop", ...result });
    const loss = result.life_playback?.find(row => row.seat === "B")?.delta ?? 0;
    fixture.setLocalZones({ life: kind === "life" ? 42 : 40 });
    if (result.playback) fixture.setAdditionalBoards({ C: { in: 1, life: 38 } });
    await fixture.publish(null, "active", [], cards, [], [], { life: result.playback ? 39 : 40 + 2 * loss, lib_n: 6, gy });
    await expect(active).toContainText(steps[0]);
    await expect(page.locator("[data-meridian-activity-slot], [data-meridian-viewer-slot]")).toHaveCount(0);
    await expect(page.getByText("Requested stop")).toHaveCount(0);
    await page.clock.runFor(240);
    await expect(active).toContainText(steps[1]);
    await expect(banner).toContainText("0 / 2 repeats");
    await expect(plinth("B")).toHaveText("40");
    await page.clock.runFor(240);
    await expect(active).toContainText(steps[0]);
    await expect(banner).toContainText("1 / 2 repeats");
    await expect(plinth("B")).toHaveText(String(result.playback ? 39 : 40 + loss));
    if (kind === "life") await expect(plinth("A")).toHaveText("41");
    if (result.playback) await expect(plinth("C")).toHaveText("39");
    if (first) await expect(rail).toContainText(first);
    if (result.token_playback) {
      await expect(page.locator('[data-scene-key][data-card-ref="T1"]')).toHaveCount(1);
      await expect(page.locator('[data-scene-key][data-card-ref="T2"]')).toHaveCount(0);
    }
    const creature = page.locator('[data-scene-key][data-card-ref="A1"]');
    if (result.counter_playback) await expect(creature).not.toHaveAttribute("aria-description", /8 .*counters/);
    if (result.mill_playback) await expect(page.getByTestId("zone-B-graveyard")).toHaveAttribute("data-card-ref", "M2");
    await page.clock.runFor(105);
    await expect(active).toContainText(steps[1]);
    await page.clock.runFor(105);
    await expect(banner).toContainText("2 / 2 repeats");
    await expect(active).toHaveCount(0);
    if (result.playback) await expect(plinth("C")).toHaveText("38");
    await page.clock.runFor(380);
    await expect(banner).toHaveCount(0);
    await expect(page.locator("[data-meridian-activity-slot]")).toBeVisible();
    if (result.counter_playback) await expect(creature).toHaveAttribute("aria-description", /8 .*counters/);
    expect(fixture.commands).toHaveLength(0);
    expect(fixture.loopResponses).toHaveLength(0);
  });
}

test("@T13 Meridian loop sequence bounds long counter results and delays the winner", async ({ page }) => {
  const fixture = await playbackTable(page);
  fixture.setWinner("A");
  const result = { id: "large", completed: 200, selected: 200, reason: null,
    counter_playback: { target: "Test creature", counter: "charge" } };
  fixture.showLoop(null, [], result);
  await fixture.publish(null, "complete");
  await expect(page.getByTestId("loop-playback")).toContainText("0 / 200 repeats");
  await page.clock.runFor(240);
  await expect(page.getByText("Test creature gained 1 charge counter")).toBeVisible();
  await expect(page.getByTestId("game-over-banner")).toHaveCount(0);
  fixture.showLoop(null, [], result);
  await page.clock.fastForward(7760);
  await expect(page.getByTestId("loop-playback")).toContainText("200 / 200 repeats");
  await page.clock.runFor(380);
  await expect(page.getByTestId("game-over-banner")).toContainText("Seat A wins.");
  expect(fixture.commands).toHaveLength(0);
});

test("@T35 approved public prints remain on the retiring boards through the final damage replay", async ({ page }) => {
  await page.setViewportSize({width:1366,height:768});
  await page.emulateMedia({ reducedMotion: "no-preference" });
  await page.addInitScript(id => localStorage.setItem("np:tabletop:v1:" + id, JSON.stringify({scene:false})),guestId);
  const fixture = await table(page, {autoPass:false}, "A", "/tabletop");
  const webp = "UklGRjQAAABXRUJQVlA4ICgAAABwAQCdASoBAAEAAUAmJaACdAGIQAD+9j/YMttoff/JT/7yv9d2zAAA";
  const land = { id:"C20", cid:"4c6a0c30", n:"Urza's Saga", t:"Enchantment Land" };
  const source = { id:"A1", n:"Walking Ballista", t:"Artifact Creature" };
  const feeder = { id:"A2", n:"Carrion Feeder", t:"Creature" };
  const originals: string[] = [];
  await page.route("**/artwork/status", r => r.fulfill({json:{active:true,epoch:1,saved_version:"one",approved_seats:["C"]}}));
  await page.route("**/artwork/preload", r => r.fulfill({json:{version:"one",faces:[],originals:[]}}));
  await page.route("**/artwork/image?**", r => r.fulfill({json:{
    webp,asset:"a".repeat(64),card:{name:land.n,type_line:land.t,colors:[],artwork_kind:"full_card"},
  }}));
  await page.route("**/api/v1/cards/4c6a0c30/image?**", r => {originals.push(r.request().url());return r.abort();});
  fixture.setAdditionalBoards({ C:{in:1,life:40,bf:[land]}, D:{in:1,life:40} });
  await fixture.publish(null, "active", [], [source,feeder], [], [], {life:38,lib_n:0,gy:[]});
  const permanent = page.getByTestId("meridian-field").locator("[data-card-ref='C20'][data-scene-key]");
  await expect(permanent).toHaveAttribute("data-saved-print","true");
  fixture.setWinner("A");
  fixture.setOpponentEliminated(true);
  fixture.setAdditionalBoards({ C:{in:0,life:0}, D:{in:0,life:0} });
  fixture.showLoop(null,[],{id:"finish",selected:118,completed:118,reason:null,
    damage_motion:{source:source.id,feeder:feeder.id},
    playback:[{seat:"B",starting_life:38,repeats:38},{seat:"C",starting_life:40,repeats:40},{seat:"D",starting_life:40,repeats:40}]});
  await fixture.publish(null,"complete",[],[source,feeder],[],[],{life:0,lib_n:0,gy:[]});
  await expect(page.getByLabel("Loop repeats shown")).toBeVisible();
  await expect(permanent).toHaveAttribute("data-saved-print","true");
  await expect(permanent.locator("img").first()).toHaveAttribute("src",/^data:image\/webp/);
  expect(originals).toEqual([]);
  expect(fixture.commands).toHaveLength(0);
});

test("@T13 Meridian loop sequence advances all 118 public damage hits before the winner", async ({ page }) => {
  const fixture = await playbackTable(page);
  fixture.setWinner("A");
  fixture.setOpponentEliminated(true);
  fixture.setAdditionalBoards({ C: { in: 0, life: 0 }, D: { in: 0, life: 0 } });
  fixture.showLoop(null, [], { id: "lethal", selected: 118, completed: 118, reason: null,
    damage_motion: { source: "A1", feeder: "A2" },
    playback: [{ seat: "B", starting_life: 38, repeats: 38 }, { seat: "C", starting_life: 40, repeats: 40 },
      { seat: "D", starting_life: 40, repeats: 40 }] });
  await fixture.publish(null, "complete", [], [
    { id: "A1", n: "Walking Ballista", t: "Artifact Creature" },
    { id: "A2", n: "Carrion Feeder", t: "Creature" },
  ], [], [], { life: 0, lib_n: 0, gy: [] });
  const progress = page.getByLabel("Loop repeats shown");
  const winner = page.getByTestId("game-over-banner");
  const target = page.locator('[data-volley-target="true"]');
  await expect(target).toHaveAttribute("data-player-ref", "B");
  await page.clock.fastForward(4065);
  await expect(progress).toHaveAttribute("value", "38");
  await page.clock.fastForward(760);
  await expect(target).toHaveAttribute("data-player-ref", "C");
  await expect(progress).toHaveAttribute("value", "39");
  await page.clock.fastForward(4229);
  await expect(target).toHaveAttribute("data-player-ref", "D");
  await expect(progress).toHaveAttribute("value", "79");
  await page.clock.fastForward(3469);
  await expect(progress).toHaveAttribute("value", "118");
  await expect(winner).toHaveCount(0);
  await page.clock.runFor(1200);
  await expect(winner).toHaveCount(0);
  await page.clock.runFor(720);
  await expect(winner).toContainText("Seat A wins.");
  expect(fixture.commands).toHaveLength(0);
});

test("@T13 Meridian shows only the completed damage prefix and can skip without issuing another command", async ({ page }) => {
  await page.setViewportSize({ width: 1366, height: 768 });
  await page.emulateMedia({ reducedMotion: "no-preference" });
  const fixture = await table(page, { autoPass: false }, "A", "/tabletop");
  const sources = [
    { id: "A1", n: "Walking Ballista", t: "Artifact Creature", p: 2, q: 2, ctr: { "+1/+1": 1 } },
    { id: "A2", n: "Carrion Feeder", t: "Creature", p: 1, q: 1 },
  ];
  await fixture.publish(null, "active", [], sources, []);
  const result = { id: "approved", completed: 37, selected: 118, reason: "Requested stop",
    damage_motion: { source: "A1", feeder: "A2" },
    playback: [{ seat: "B", starting_life: 38, repeats: 37 }] };
  fixture.showLoop(null, [], result);
  await fixture.publish(null, "active", [], sources, [], [], { lib_n: 88, gy: [], life: 1 });
  const banner = page.getByTestId("loop-playback");
  await expect(banner).toContainText("/ 37 repeats");
  await expect(page.locator('[data-meridian-plinth][data-player-ref="B"]')).toHaveAttribute("data-volley-target", "true");
  await banner.getByRole("button", { name: "Skip to result" }).click();
  await expect(banner).toHaveCount(0);
  await expect(page.locator('[data-meridian-plinth][data-player-ref="B"] strong')).toHaveText("1");
  await page.emulateMedia({ reducedMotion: "reduce" });
  fixture.showLoop(null, [], { ...result, id: "other" });
  await fixture.publish(null, "active", [], sources, [], [], { lib_n: 88, gy: [], life: 1 });
  await expect(banner).toHaveCount(0);
  expect(fixture.commands).toHaveLength(0);
});

async function holdRepeatClock(page: Page) {
  // The shell knows the renderer before its lazy scene has mounted.
  // Wait for the life readout before freezing presentation time.
  const meridian = await page.locator(".game-shell").getAttribute("data-tabletop") === "true";
  const life = page.locator(meridian ? '[data-meridian-plinth][data-player-ref="B"] > strong' : '[data-player-ref="B"].life');
  await expect(life).toBeVisible();
  await page.clock.pauseAt(await page.evaluate(() => Date.now() + 1000));
  return { meridian, life, opening: meridian ? 240 : 100, interval: meridian ? 105 : 100 };
}

test("@T13 plays each resolved repeat on the battlefield before showing the result", async ({ page }) => {
  await page.clock.install();
  const fixture = await table(page);
  await fixture.publish(null);
  const timing = await holdRepeatClock(page);
  fixture.showLoop(null, [], { id: "resolved-loop", selected: 12, completed: 12, reason: null,
    playback: [{ seat: "B", starting_life: 10, repeats: 4 }, { seat: "A", starting_life: 48, repeats: 8 }] });
  await fixture.publish(null, "complete");
  const playback = page.getByTestId("loop-playback");
  const opponentLife = timing.life;
  await expect(playback).toContainText("0 / 12 repeats");
  await expect(opponentLife).toHaveAttribute("aria-label", "10 life");
  await expect(page.getByTestId("game-over-banner")).toHaveCount(0);
  await page.clock.runFor(timing.opening);
  await expect(playback).toContainText("1 / 12 repeats");
  await expect(opponentLife).toHaveAttribute("aria-label", "9 life");
  await page.clock.runFor(timing.interval);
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
  const timing = await holdRepeatClock(page);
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
  await page.clock.runFor(timing.opening);
  const counts = timing.meridian ? page.getByRole("region", { name: "Loop sequence" }) : page.getByTestId("loop-mill-counts");
  await expect(counts).toContainText("Library 6 · Graveyard 3");
  await expect(library).toHaveAttribute("aria-label", "Library 6");
  await expect(graveyard).toContainText("Milled card 2");
  await expect(timing.life).toHaveAttribute("aria-label", "32 life");
  await page.clock.runFor(timing.interval);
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

test("@browser-rules @T26 offers a cancellable pass through an available instant and restores control on cancel", async ({ page }) => {
  const fixture = await table(page,{autoPass:true},"B","/tabletop");
  const instant = {id:"A16",n:"Anguished Unmaking",t:"Instant",m:"{1}{W}{B}"};
  const cast = {id:"cast:A16",action:"cast",card:"A16",label:"Cast Anguished Unmaking"};
  const priority = (id:string):Decision => ({...policyPriority,id,allow:["pass","cast"],
    legal_actions:[{id:"pass",action:"pass"},cast]});
  await fixture.publish(priority("respond-1"),"active",[],[],[],[instant]);
  const arm = page.getByRole("button",{name:"Pass until my turn",exact:true});
  const cancel = page.getByRole("button",{name:"Passing until my turn · Cancel",exact:true});
  await expect(arm).toBeVisible();
  await arm.click();
  await expect.poll(()=>fixture.commands.length).toBe(1);
  await fixture.publish(null,"active",[],[],[],[instant]);
  await expect(cancel).toBeEnabled();
  await cancel.click();
  await fixture.publish(priority("respond-2"),"active",[],[],[],[instant]);
  await expect(page.getByTestId("action-pass")).toBeEnabled();
  await expect(cancel).toHaveCount(0);
  expect(fixture.commands.map(c=>c.decision_id)).toEqual(["respond-1"]);
});

test("@browser-rules @T26 selecting a creature cast stop starts passing, skipping copies and unrelated spells", async ({page}) => {
  const fixture=await table(page,{autoPass:false},"B","/tabletop");
  const offer=(id:string): Decision=>({...policyPriority,id,allow:["pass","cast"],
    legal_actions:[{id:"pass",action:"pass"},{id:"cast:A14",action:"cast",card:"A14"}]});
  await fixture.publish(offer("initial"));
  await page.locator("[data-priority-stops]").press("Enter");
  const check=page.getByRole("checkbox",{name:"Opponent casts a creature",exact:true});
  await check.check();
  await expect.poll(()=>fixture.commands.map(c=>c.decision_id)).toEqual(["initial"]);
  await page.keyboard.press("Escape");
  await fixture.publish(offer("instant"),"active",[{id:"S1",ctl:"B",n:"Spell",kind:"spell",t:"Instant"}]);
  await expect.poll(()=>fixture.commands.length).toBe(2);
  await fixture.publish(offer("copy"),"active",[{id:"S2",ctl:"B",n:"Copy",kind:"spell_copy",t:"Creature",trace:{copied:true}}]);
  await expect.poll(()=>fixture.commands.length).toBe(3);
  await fixture.publish(offer("creature"),"active",[{id:"S3",ctl:"B",n:"Ornithopter",kind:"spell",t:"Artifact Creature — Thopter"}]);
  await expect(page.getByTestId("priority-label")).toHaveText("Opponent cast a creature");
  await expect(page.getByTestId("action-pass")).toBeEnabled();
  expect(fixture.commands).toHaveLength(3);
});

test("@browser-rules @T35 counterspell points to the floating target and names it in the stack", async ({page})=>{
  await page.clock.install();
  await page.emulateMedia({reducedMotion:"no-preference"});
  const fixture=await table(page,{autoPass:false},"B","/tabletop");
  await page.route("**/api/v1/cards/*/image?**",route=>route.fulfill({
    contentType:"image/svg+xml",body:'<svg xmlns="http://www.w3.org/2000/svg" width="488" height="680"><rect width="488" height="680" fill="#273641"/></svg>',
  }));
  const bolt={id:"S14",n:"Lightning Bolt",cid:"abcd0014",kind:"spell",ctl:"B",targets:["A12"],trace:{origin:"hand"}};
  const counter={id:"S15",n:"Counterspell",cid:"abcd0015",kind:"spell",ctl:"A",targets:["S14"],trace:{origin:"hand"}};
  const bird={id:"A12",n:"Birds of Paradise",t:"Creature",p:0,q:1};
  await fixture.publish(null,"active",[],[bird],[]);
  const field=page.getByTestId("meridian-field");
  await expect(field.locator("canvas").first()).toBeVisible();
  const put = async (card:typeof bolt, rows:typeof bolt[],id:number) => {
    fixture.showMotionEvents([{id,c:"stack.cast",pub:true,a:card.ctl,s:"Cast",motion:{v:1,kind:"stack",ref:card.id}}]);
    await publishOnFreshFrames(page,()=>fixture.publish(null,"active",rows,[bird],[]));
    await expect(field.locator('[data-tableau-ref="'+card.id+'"]')).toBeVisible();
  };
  await put(bolt,[bolt],100);
  await put(counter,[counter,bolt],101);
  const arrows=page.getByTestId("target-arrow-layer");
  await expect(arrows).toHaveAttribute("data-spell-target","S14");
  await expect(arrows).toHaveAttribute("data-arrow-count","1");
  await expect(page.locator('[data-stack-ref="S15"] [data-stack-target-summary]')).toHaveText("→ Lightning Bolt");
  await expect(page.locator('[data-stack-ref="S14"] [data-stack-target-summary]')).toContainText("Birds of Paradise");
  expect(fixture.commands).toHaveLength(0);
});

test("@browser-lifecycle @T35 a spell exposes X and public cost details, then a state-based death follows the correct owner", async ({page})=>{
  await page.clock.install();
  await page.emulateMedia({reducedMotion:"no-preference"});
  const fixture=await table(page,{autoPass:false},"B","/tabletop");
  await page.route("**/api/v1/cards/*/image?**",route=>route.fulfill({
    contentType: "image/svg+xml",
    body: '<svg xmlns="http://www.w3.org/2000/svg" width="488" height="680"><rect width="488" height="680" fill="#2e2543"/></svg>',
  }));
  const spell={id:"S1",ctl:"B",n:"Toxic Deluge",cid:"afaef788",t:"Sorcery",kind:"spell",x:2,
    trace:{origin:"hand",paid:{mana:{B:1,C:2}}}};
  const bird={id:"B08",n:"Birds of Paradise",cid:"d3a0b660",t:"Creature — Bird",p:0,q:1};
  const second={id:"A10",n:"Llanowar Elves",cid:"00000010",t:"Creature",p:1,q:1};
  const survivor={id:"A28",n:"Mishra, Eminent One",t:"Legendary Creature",p:5,q:4};
  await fixture.publish(null,"active",[],[bird,survivor],[second],[],{lib_n:55,gy:[]});
  await expect(page.getByTestId("meridian-field")).toHaveAttribute("data-field-renderer","webgl");
  await expect(page.getByTestId("meridian-field").locator("canvas")).toHaveAttribute("data-environment", /.+/);
  fixture.showMotionEvents([{id:45,a:"B",c:"stack.cast",pub:true,motion:{v:1,kind:"stack",ref:"S1"}}]);
  await publishOnFreshFrames(page,()=>fixture.publish(null,"active",[spell],[bird,survivor],[second],[],{lib_n:55,gy:[]}));
  const row=page.locator('[data-stack-ref="S1"]').filter({has:page.locator("[data-chosen-x]")}).first();
  await expect(row.locator("[data-chosen-x]")).toHaveText("X = 2");
  await row.getByRole("button",{name:/Inspect Toxic Deluge/}).click();
  const details=page.getByTestId("stack-trace");
  await expect(details).toContainText("X = 2");
  await expect(details).toContainText("Hand");
  await details.getByRole("button",{name:"Clear trace"}).click();
  await page.locator("[data-tableau-ref=S1]").click();
  await expect(details).toContainText("X = 2");
  expect(await details.evaluate(node => node.scrollHeight - node.clientHeight)).toBeLessThanOrEqual(1);
  await expect(row).toBeInViewport({ratio:.99});
  await captureChoiceDock(page,"deluge-cast");
  await page.evaluate(()=>{
    const log:string[][]=[];
    (window as Window & {deaths?:string[][]}).deaths=log;
    new MutationObserver(records=>{
      for(const r of records){
        const arrivals=[...r.addedNodes].flatMap(n=>n instanceof HTMLElement&&n.dataset.stateDeath
          ? [[n.dataset.stateDeath,n.dataset.outcomeSeat,n.dataset.outcomePile].join("/")] : []);
        if(arrivals.length)log.push(arrivals.sort());
      }
    }).observe(document,{childList:true,subtree:true});
  });
  fixture.showMotionEvents([{id:47,c:"effect.mass_modify",a:"B",pub:true},
    {id:48,c:"stack.resolve",a:"B",pub:true,motion:{v:1,kind:"stack",ref:"S1"}},
    {id:49,c:"state.creatures_died",pub:true,cards:[bird,second].map(({id,cid,n})=>({id,cid,n}))}]);
  fixture.setLocalZones({gy:[second]});
  await publishOnFreshFrames(page,()=>fixture.publish(null,"active",[],[{...survivor,p:3,q:2}],[],[],{lib_n:55,gy:[bird]}));
  await expect.poll(()=>page.evaluate(()=>(window as Window & {deaths?:string[][]}).deaths)).toEqual([["A10/A/gy","B08/B/gy"]]);
  await expect(page.locator("[data-state-death]")).toHaveCount(0);
  await expect(details).toHaveCount(0);
  expect(fixture.commands).toEqual([]);
});

test("@browser-lifecycle inspects public effect sources and clears damage and zone highlights", async ({page}) => {
  await page.setViewportSize({width: 1600, height: 900});
  const f = await table(page, {autoPass:false}, "A", "/tabletop");
  const host = {id:"A1", n:"Runeclaw Bear", t:"Creature", p:5, q:2, dmg:1,
    damage_sources:[{operation:"damage",amount:1,combat:true,source:"Scout",source_ref:"B2",seat:"B"}],
    display_v1:{stats:{base:["2","2"],reasons:[{operation:"modify_power_toughness",
      p:3,q:0,source:"Hammer",source_ref:"A2",duration:"until_unattached"}]}}};
  const hammer = {id:"A2",n:"Hammer",t:"Artifact",o:"Equipped creature gets +3/+0."};
  f.setLocalZones({gy:[{id:"B2",n:"Scout",t:"Creature"}]});
  await f.publish(null,"active",[],[host,hammer]);
  const card = page.locator('[data-scene-key][data-card-ref="A1"]').first();
  await expect(page.getByTestId("meridian-field")).toHaveAttribute("data-field-renderer","webgl",{timeout:55000});
  await card.focus();
  const viewer=page.getByRole("region",{name:"Card viewer",exact:true});
  const tip=page.getByTestId("rule-source-preview");
  await viewer.getByText("+3/0",{exact:true}).hover();
  await expect(tip).toContainText("Seat A");
  await expect(page.locator('[data-effect-source][data-card-ref="A2"]')).toHaveCount(1);
  await expect(page.locator("[data-effect-outline] path")).toHaveAttribute("d",/Q.*Q.*Q.*Q/);
  await viewer.locator(".card-inspector-marked-damage [tabindex]").hover();
  await expect(tip).toContainText("Seat B");
  await expect(tip).toContainText("combat damage");
  await expect(page.locator('[data-effect-source][data-zone-well="gy"]')).toHaveCount(1);
  await f.publish(null,"active",[],[{id:"A1",n:"Runeclaw Bear",t:"Creature",p:2,q:2}]);
  await expect(page.locator("[data-effect-source], [data-effect-outline]")).toHaveCount(0);
  await expect(tip).toHaveCount(0);
  await expect(viewer.locator(".card-inspector-marked-damage, [data-stat-change]")).toHaveCount(0);
});

test("@browser-rules queued instant uses fresh priority and never casts without confirmation", async ({page}) => {
  test.slow();
  const f=await table(page,{autoPass:true},"B","/tabletop");
  const spell={id:"A4",incarnation:1,n:"Opt",t:"Instant",m:"{U}"};
  const cast={id:"cast:A4",action:"cast",card:"A4",from:"hand"};
  const queue=page.getByRole("complementary",{name:"Planned response"});
  const hand=page.locator('[data-fan-entry="A4"]');
  f.showPriority("B");
  await f.publish(null,"active",[],[],[],[spell]);
  const request=async()=>{
    await hand.press("Enter");
    await queue.getByRole("button",{name:"Queue for next priority"}).click();
    await expect(queue).toContainText("Queued until turn end");
  };
  await request();
  await queue.getByRole("button",{name:"Cancel"}).click();
  await expect(queue).toHaveCount(0);
  await request();
  await f.publish(null,"active",[],[],[],[{...spell,incarnation:2}]);
  await expect(queue).toHaveCount(0);
  await request();
  f.showPriority("A");
  await f.publish({id:"opportunity",kind:"priority",actor:"A",sim:0,cap:"cap:fresh",allow:["cast","pass"],ctx:{},
    legal_actions:[{id:"pass",action:"pass"},cast]},"active",[{id:"S1",n:"Growth",ctl:"B",kind:"spell"}],[],[],[{...spell,incarnation:2}]);
  await expect(queue).toContainText("The stack changed");
  expect(f.commands).toHaveLength(0);
  await queue.getByRole("button",{name:"Cast spell"}).click();
  await expect.poll(()=>f.commands.map(c=>[c.capability,c.action_id])).toEqual([["cap:fresh","cast:A4"]]);
  await expect(queue).toHaveCount(0);
});

test("@browser-rules queues one exact activation and cancels without paying", async ({page}) => {
  const f=await table(page,{autoPass:true,passWithOptionalActivations:true},"B","/tabletop");
  const text="{T}: Draw a card.";
  const source={id:"A5",incarnation:1,n:"Archivist",t:"Creature",o:text,
    activation_rows:[{ref:"ab1",cost:"{T}",text,effect:"Draw a card."}]};
  const queue=page.getByRole("complementary",{name:"Planned response"});
  f.showPriority("B");
  await f.publish(null,"active",[],[source]);
  await page.locator('[data-scene-key="A5"]').press("Enter");
  const button=page.getByRole("region",{name:"Card viewer",exact:true}).locator('[data-activation="ab1"]');
  await button.click();
  await queue.getByRole("button",{name:"Queue for next priority"}).click();
  await expect(queue).toContainText("Queued until turn end");
  expect(f.commands).toHaveLength(0);
  f.showPriority("A");
  await f.publish({id:"now",kind:"priority",actor:"A",sim:0,cap:"cap:ready",allow:["activate","pass"],ctx:{},
    legal_actions:[{id:"pass",action:"pass"},{id:"tap",action:"activate",source:"A5",ability:"ab1",label:text,
      cost_summary:{tap:1}}]},"active",[],[source]);
  await expect(queue.getByRole("button",{name:"Activate",exact:true})).toBeEnabled();
  expect(f.commands).toHaveLength(0);
  await queue.getByRole("button",{name:"Cancel"}).click();
  await expect(queue).toHaveCount(0);
  await page.waitForTimeout(450);
  expect(f.commands).toHaveLength(0);
});

test("@browser-rules click pins Grenzo beside its source until an activation is chosen",async({page})=>{
  test.slow();
  await page.setViewportSize({width:1920,height:1080});
  const f=await table(page,{autoPass:false},"A","/tabletop");
  const text="{2}: Put the bottom card of your library into your graveyard.";
  const card={id:"A95",cid:"a374f99e",n:"Grenzo, Dungeon Warden",t:"Legendary Creature — Goblin Rogue",
    p:3,q:3,summoning_sick:1,ctr:{"+1/+1":1},activation_rows:[{ref:"ab2",text,cost:"{2}",effect:text.slice(5)}],
    display_v1:{stats:{base:["2","2"],reasons:[{source_ref:"A95",source:"Grenzo, Dungeon Warden",
      operation:"counters",origin:"entry",counter:"+1/+1",count:1,p:1,q:1}]}}};
  f.setDefinitions([{...card,o:"Grenzo enters with X +1/+1 counters on it.\n"+text}]);
  const activate={id:"activate:A95:ab2",action:"activate",source:"A95",ability:"ab2",cost_summary:{m:{GENERIC:2}}};
  await f.publish({id:"ready",actor:"A",kind:"priority",sim:0,ctx:{},cap:"ready",allow:["pass","activate"],
    legal_actions:[{id:"pass",action:"pass"},activate]},"active",[],[card]);
  const source=page.locator('[data-scene-key="A95"]');
  await source.hover({force:true});
  const preview=page.getByTestId("hover-card-preview");
  await expect(preview).toBeVisible();
  const existing=await preview.elementHandle();
  await source.click({force:true});
  const pinned=page.getByTestId("pinned-permanent");
  await expect(pinned).toBeVisible();
  expect(await existing!.evaluate(node=>node.isConnected)).toBe(true);
  await source.click({force:true});
  await expect(pinned).toHaveCount(0);
  await expect(preview).toHaveCount(0);
  await source.click({force:true});
  await expect(pinned).toBeVisible();
  await page.mouse.move(2,200);
  await pinned.locator("[data-stat-change]").hover();
  await expect(page.locator("[data-source-highlight]")).toContainText("enters with X");
  expect(f.commands).toHaveLength(0);
  await pinned.locator('[data-activation="ab2"]').click();
  await expect.poll(()=>f.commands.map(c=>c.action_id)).toEqual([activate.id]);
  await expect(page.getByTestId("submit-choice")).toHaveCount(0);
});

for (const campaign of [false, true]) test(
  "@browser-rules @quick-play only an explicit current cast submits the sole target in " + (campaign ? "campaign" : "ordinary play"),
  async ({ page }) => {
    await quietTable(page);
    const fixture = await table(page, { autoPass: false, autoMana: true }, "A", "/tabletop");
    fixture.setCampaign(campaign);
    const spell = { id: "A17", n: "Murder", t: "Instant", o: "Destroy target creature." };
    const creatures = [{ id: "B20", n: "First creature", t: "Creature" }, { id: "B21", n: "Second creature", t: "Creature" }];
    const publish = (id: string, refs: string[]) => {
      const schema = { groups: [{ id: "creature", min: 1, max: 1, legal_refs: refs }] };
      const field = { name: "targets", control: "targets", required: true, schema };
      const action: LegalAction = { id: "cast:A17", action: "cast", card: "A17", from: "hand", auto_pay: true,
        label: "Cast Murder", cost_options: [{ id: "normal", requirements: { GENERIC: 1, B: 2 }, target_schema: schema }],
        form: { v: 1, submit_label: "Cast spell", fields: [], variants: { field: "cost_option", default: "normal",
          required: false, options: [{ value: "normal", fields: [field] }] } } };
      return fixture.publish({ id, cap: "cap:" + id, actor: "A", kind: "priority", sim: 0, allow: ["cast", "pass"],
        ctx: {}, legal_actions: [action, { id: "pass", action: "pass" }] }, "active", [], [], creatures, [spell]);
    };
    await publish("old", ["B20"]);
    const card = page.locator('[data-fan-entry="A17"]');
    await card.click();
    await expect(card).toHaveAttribute("data-latched", "true");
    expect(fixture.commands).toHaveLength(0);
    await publish("choose", ["B20", "B21"]);
    await card.press("Enter");
    await expect(page.getByTestId("public-action-draft")).toBeVisible();
    await publish("current", ["B21"]);
    await expect(page.getByTestId("public-action-draft")).toHaveCount(0);
    expect(fixture.commands).toHaveLength(0);
    await card.press("Enter");
    await expect.poll(() => fixture.commands.length).toBe(1);
    expect(fixture.commands[0]).toMatchObject({ action_id: "cast:A17", decision_id: "current", capability: "cap:current",
      expected_view_revision: 3, choices: { cost_option: "normal", targets: { creature: ["B21"] } } });
    await expect(page.getByTestId("public-action-draft")).toHaveCount(0);
    await card.press("Enter");
    await publish("fresh", ["B20"]);
    expect(fixture.commands).toHaveLength(1);
  },
);

test("@browser-rules @quick-play the chosen Mind Stone line activates once without another prompt", async ({ page }) => {
  await quietTable(page);
  const fixture = await table(page, { autoPass: false, autoMana: true }, "A", "/tabletop");
  const lines = [
    { ref: "tap", cost: "{T}", effect: "Add {C}." },
    { ref: "draw", cost: "{1}, {T}, Sacrifice this artifact", effect: "Draw a card." },
  ].map((line, index) => ({ ...line, line: index, text: line.cost + ": " + line.effect }));
  const stone = { id: "A21", n: "Mind Stone", t: "Artifact", o: lines.map(row => row.text).join("\n"), activation_rows: lines };
  const offers: LegalAction[] = [
    { id: "activate:A21:tap", action: "activate", source: stone.id, ability: "tap", mana_ability: true, cost_summary: { tap: 1 } },
    { id: "activate:A21:draw", action: "activate", source: stone.id, ability: "draw", cost_summary: { m: { GENERIC: 1 }, tap: 1, sac_self: 1 } },
  ];
  for (const [index, ability] of ["tap", "draw"].entries()) {
    await fixture.publish({ id: ability, cap: "cap:" + ability, kind: "priority", actor: "A", sim: 0, ctx: {},
      allow: ["activate", "pass"], legal_actions: [...offers, { id: "pass", action: "pass" }] }, "active", [], [stone]);
    await page.locator('[data-scene-key="A21"]').press("Enter");
    const lines = page.getByTestId("pinned-permanent").locator(".inline-activation");
    await expect(lines).toHaveCount(2);
    expect(fixture.commands).toHaveLength(index);
    await lines.nth(index).click();
    await expect.poll(() => fixture.commands.length).toBe(index + 1);
    expect(fixture.commands[index]).toMatchObject({ action_id: offers[index].id, decision_id: ability, choices: {} });
    await expect(page.getByTestId("choice-dialog")).toHaveCount(0);
    await expect(page.getByTestId("public-action-draft")).toHaveCount(0);
  }
});

test("@browser-rules @quick-play a targeted activation needs a chosen line and one mandatory target", async ({ page }) => {
  await quietTable(page);
  const fixture = await table(page, { autoPass: false, autoMana: true }, "A", "/tabletop");
  const text = "{T}: Target player draws a card.";
  const card = { id: "A18", t: "Artifact", n: "Scepter", o: text,
    activation_rows: [{ ref: "use", cost: "{T}", effect: "Target player draws a card.", text }] };
  const activate = { id: "activate:A18:use", action: "activate", source: card.id, ability: "use", cost_summary: { tap: 1 },
    form: { v: 1, submit_label: "Activate", fields: [{ name: "targets", control: "targets", required: true,
      schema: { groups: [{ id: "player", min: 1, max: 1, legal_refs: ["B"] }] } }] } };
  await fixture.publish({ id: "targeted", cap: "cap:targeted", actor: "A", kind: "priority", sim: 0, ctx: {},
    allow: ["activate", "pass"], legal_actions: [activate, { id: "pass", action: "pass" }] }, "active", [], [card]);
  await page.locator('[data-scene-key="A18"]').press("Enter");
  const line = page.getByTestId("pinned-permanent").locator('[data-activation="use"]');
  await expect(line).toBeVisible();
  expect(fixture.commands).toHaveLength(0);
  await line.press("Enter");
  await expect.poll(() => fixture.commands.map(command => [command.action_id, command.choices]))
    .toEqual([[activate.id, { targets: { player: ["B"] } }]]);
  await expect(page.getByTestId("public-action-draft")).toHaveCount(0);
});

test("@browser-rules X payment keeps Cancel and Cast spell equally wide in manual mode",async({page})=>{
  test.slow();
  await page.setViewportSize({width:1920,height:1080});
  const f=await table(page,{autoPass:false,autoMana:false},"A","/tabletop");
  const spell={id:"A12",n:"Grenzo, Dungeon Warden",t:"Creature",m:"{X}{B}{R}"};
  const cast:LegalAction={action:"cast",id:"cast:A12",card:"A12",from:"hand",
    form:{v:1,fields:[{control:"integer",name:"x",required:true,label:"X",minimum:0,maximum:4}],submit_label:"Cast spell"}};
  await f.publish({id:"pick-x",cap:"pick-x",actor:"A",kind:"priority",allow:["cast","pass"],sim:0,ctx:{},
    legal_actions:[cast,{action:"pass",id:"pass"}]},"active",[],[],[],[spell]);
  await page.locator('[data-fan-entry="A12"]').press("Enter");
  const form=page.locator("form[data-compact-payment]");
  await expect(form).toBeVisible();
  const cancel=form.getByTestId("cancel-choice");
  const send=form.getByTestId("submit-choice");
  await expect.poll(async()=>Math.abs((await cancel.boundingBox())!.width-(await send.boundingBox())!.width)).toBeLessThan(1);
  await cancel.click();
  expect(f.commands).toHaveLength(0);
});

test("@browser-lifecycle Classic keeps an Alt pin through a pass and an uncertain cast until retry succeeds", async ({ page }) => {
  const fixture = await table(page, { autoPass: false });
  const hand = [{ id: "A01", n: "Forest", t: "Land" }];
  fixture.setLocalZones({ cmd: [{ id: "A02", n: "Isamaru, Hound of Konda", t: "Legendary Creature" }] });
  const priority = (id: string): Decision => ({
    id, kind: "priority", actor: "A", sim: 0, allow: ["cast", "pass"], cap: "cap:" + id, ctx: {},
    legal_actions: [{ id: "pass", action: "pass" },
      { id: "hound", action: "cast", card: "A02", from: "command", label: "Cast Isamaru" }],
  });
  await fixture.publish(priority("first"), "active", [], [], [], hand);
  const pinned = page.getByRole("complementary", { name: /Pinned card viewer/ });
  await page.keyboard.press("Alt");
  await expect(pinned).toBeVisible();
  await page.getByTestId("action-pass").press("Enter");
  await expect.poll(() => fixture.commands.length).toBe(1);
  await fixture.publish(priority("second"), "active", [], [], [], hand);
  await expect(pinned).toBeVisible();
  await page.route("**/games/*/commands", route => route.abort("connectionreset"), { times: 1 });
  await page.getByTestId("action-hound").press("Enter");
  const retry = page.getByRole("button", { name: "Retry exact command" });
  await expect(retry).toBeVisible();
  await expect(pinned).toBeVisible();
  await retry.click();
  await expect.poll(() => fixture.commands.map(command => command.action_id)).toEqual(["pass", "hound"]);
  await expect(pinned).toHaveCount(0);
});
