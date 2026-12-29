import { expect, type Page } from "@playwright/test";
import { createHash } from "node:crypto";
import { canonicalizeState } from "./tableAuth";

// Only public campaign presentation and the pilot's own projection are supplied.
export async function duel(page: Page, mode: "campaign" | "unrelated" | "ordinary" | "classic" | "boss" | "legacy" = "campaign", device: { environment?: string; scene?: boolean } = {}) {
  const id = "4".repeat(32), room = "5".repeat(32), guest = "6".repeat(32);
  const title = "Defend Stonebridge";
  const hero = { id: "3364bad6-6d0a-4141-b410-86e3d9e1916e", name: "Juri, Master of the Revue" };
  const enemy = mode === "boss" ? { id: "388168b3-ec68-4af2-b88c-6a5ec88c15f6", name: "Ayara, First of Locthwain" }
    : { id: "befb211f-37ca-4083-98d4-9ff1f28be3f2", name: "Goreclaw, Terror of Qal Sisma" };
  const catalog = { cards: { [hero.id]: hero, [enemy.id]: enemy }, towns: { crossroads: { name: "Stonebridge" } },
    enemies: { guard: { name: mode === "boss" ? "The Ashen Court" : "The Long Caravan", commander: enemy.id } } };
  const save = { game_id: mode === "unrelated" ? "0".repeat(32) : id, state: {
    content_version: mode === "legacy" ? "ember-march-v1" : undefined,
    selected: "Siege", loadouts: { Siege: { deck: { commander: hero.id } } },
    active: mode === "boss" ? { title: "The final assault", town: null, kind: "boss", enemy: "guard", assisted: true }
      : { title, town: "crossroads", kind: "defense", enemy: "guard" },
  } };
  let socket: import("@playwright/test").WebSocketRoute | undefined;
  let revision = 0;
  const requests: string[] = [];
  function lifecycle(complete = false, draw = false) {
    return { game_id: id, room_id: room, campaign: mode !== "ordinary", format_profile: "commander_duel",
      status: complete ? "complete" : "active", game_over: complete, state_revision: revision,
      commands: revision, events: 0, decisions: 0, turn_sequence: complete ? 15 : 0,
      phase: complete ? "precombat_main" : "setup", step: complete ? "main" : "mulligan",
      role: "player", seat: "A", owner: true, spectator: false, active_player: "A",
      pending_principals: complete ? [] : ["pilot:A"], winner: complete && !draw ? "A" : null, draw,
      persistence: { pending: false } };
  }
  await page.addInitScript(({ guest, room, device }) => {
    sessionStorage.setItem("commander-room", room);
    localStorage.setItem("np:tabletop:v1:" + guest, JSON.stringify({ environment: "quiet", motion: false, ...device }));
  }, { guest, room, device });
  await page.route("**/api/v1/**", async route => {
    const path = new URL(route.request().url()).pathname.slice("/api/v1".length);
    const send = (json: unknown) => route.fulfill({ json });
    if (path.startsWith("/campaign")) requests.push(route.request().method() + " " + path);
    if (path === "/system") return send({ card_data: { ready: true } });
    if (path === "/me") return send({ guest: { guest_id: guest, display_name: "River", expires_at: "2099-01-01" } });
    if (path === "/me/table-preferences") return send({ guest_id: guest, preferences: {}, colors: null });
    if (path === "/campaign") return send(save);
    if (path === "/campaign/catalog") {
      if (mode !== "legacy") return send(catalog);
      const version = new URL(route.request().url()).searchParams.get("version");
      return version === save.state.content_version
        ? send({ ...catalog, version })
        : send({ ...catalog, version: "ember-march-v2", enemies: { guard: { name: "New rival", commander: hero.id } } });
    }
    if (path === "/rooms/" + room) return send({ room: { game_id: id, room_id: room, status: "active",
      owner_guest_id: guest, seat_count: 2, seats: [], format_profile: "commander_duel", spectator: false } });
    if (path === "/games/" + id) return send({ game: lifecycle() });
    if (path.endsWith("/commands")) {
      const { command_id, decision_id } = route.request().postDataJSON();
      return send({ receipt: { command_id, decision_id, game_id: id, state_revision: revision, state_changed: false,
        code: mode === "ordinary" ? "invalid_action" : "stale_decision", ok: false,
        summary: "A relevant command error.", event_ids: [], replayed: false } });
    }
    if (path.endsWith("/table-talk")) return send({ targets: [], messages: [] });
    if (path.startsWith("/cards/")) return route.fallback();
    return route.fulfill({ status: 404 });
  });
  await page.routeWebSocket("**/api/v1/games/" + id + "/stream", stream => { socket = stream; });
  await page.goto(mode === "classic" ? "/" : "/tabletop");
  await expect.poll(() => !!socket).toBe(true);
  async function publish(complete: boolean, draw = false, playing = false) {
    revision++;
    const game = lifecycle(complete, draw);
    if (playing) Object.assign(game, { turn_sequence: 15, phase: "precombat_main", step: "main" });
    const hand = Array.from({ length: 7 }, (_, i) => ({ id: "A" + (i + 1), n: "Mountain",
      cid: "a3fb7228-e76b-4e96-a40e-20b5fed75685", t: "Basic Land — Mountain", o: "{T}: Add {R}." }));
    const state = { game: { id }, players: {
      A: { life: 36, in: 1, hand, hand_n: 7, cmd: [{ id: "A0", cid: hero.id, n: hero.name, cmd: mode === "ordinary" ? 1 : 0 }],
        bf: playing || complete ? [{ id: "A8", cid: "228fbae1-423e-461d-b8c3-55786938a3cb", n: "Thermo-Alchemist",
          p: 0, q: 3, t: "Creature — Human Shaman" }] : [], turns_begun: 8 },
      B: { life: complete && !draw ? -2 : 40, in: complete && !draw ? 0 : 1, hand_n: 7,
        cmd: [{ id: "B0", cid: enemy.id, n: enemy.name }], bf: [] },
    }, stack: [], turn: { active: "A", priority: "A", seq: game.turn_sequence, phase: game.phase, step: game.step } };
    const events = complete ? [
      { id: 24, c: "effect.damage", a: "A", pub: true, s: "Thermo-Alchemist dealt 3 damage to Seat B." },
      { id: 25, c: "stack.resolve", a: "A", pub: true, s: "This creature deals 1 damage to each opponent." },
      { id: 26, c: "player.eliminated", a: "B", pub: true, s: "Lost the game after reaching -2 life." },
      { id: 27, c: "player.eliminated", a: "B", pub: false, s: "Lost the game after private evidence." },
      ...(draw ? [] : [{ id: 28, c: "game.win", a: "A", pub: true, s: "A won the game." }]),
    ] : Array.from({ length: 14 }, (_, i) => {
      const a = i < 7 ? "A" : "B";
      return { id: i + 1, c: "card.draw", pub: true, a, s: a + " drew 1 card(s)." };
    });
    const decision = complete || playing ? null : { id: "first", kind: "mulligan.declare", actor: "A", sim: 0, cap: "fixture",
      ctx: { bottom_on_keep: 0, if_mulligan: { draw: 7, bottom: 1 } }, allow: ["keep", "mulligan"],
      legal_actions: [{ id: "keep", action: "keep" }, { id: "mulligan", action: "mulligan" }] };
    socket!.send(JSON.stringify({ type: "projection", game, packet: { v: "3.0", mode: "full", principal: "pilot:A",
      base: null, view_revision: revision, pkt: revision, decision, state, events, defs: [],
      view: createHash("sha256").update(canonicalizeState(state)).digest("hex").slice(0, 20) } }));
    await expect(page.locator(".game-shell")).toHaveAttribute("data-view-revision", String(revision));
  }
  await publish(false);
  return { title, requests, publish };
}
