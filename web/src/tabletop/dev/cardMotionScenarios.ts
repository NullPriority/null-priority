import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol.ts";
import type { ProjectedView } from "../../protocol.ts";
import { reviewCardsReady, reviewFace } from "./fixtureRoster.ts";

type Row = Record<string, JsonValue>;

// The offline gallery has the complete local printing roster. Planner tests
// run without any local exports, so they only need the public face fields.
export function scenario(base: ProjectedView, id: string, title?: string,
    lookup: typeof reviewFace | undefined = reviewCardsReady ? reviewFace : undefined) {
  function printed(name: string, cid: string, ref: string, seat = "A"): Row {
    return lookup ? lookup(name, ref, seat) : { id: ref, cid, n: name, owner: seat, ctl: seat };
  }
  const before = structuredClone(base);
  before.events = [];
  before.state.stack = [];
  before.decision = null;
  delete before.receivedAt;
  const after = structuredClone(before);
  after.fullSnapshot = false;
  after.packetNumber++;
  after.viewRevision++;
  after.baseViewHash = before.viewHash;
  after.viewHash += "-" + id;
  const player = (view: ProjectedView, seat = "A") => record(record(view.state.players)[seat]);
  const rows = (view: ProjectedView, zone: string, seat = "A") => list(player(view, seat)[zone]).map(record);
  const set = (view: ProjectedView, zone: string, cards: Row[], seat = "A") => {
    const row = player(view, seat);
    row[zone] = cards;
    if (zone === "hand" || zone + "_n" in row) row[zone + "_n"] = cards.length;
  };
  const add = (view: ProjectedView, zone: string, card: Row, seat = "A") =>
    set(view, zone, [...rows(view, zone, seat), card], seat);
  const take = (view: ProjectedView, zone: string, card: Row, seat = "A") =>
    set(view, zone, rows(view, zone, seat).filter(c => c.id !== card.id), seat);
  const libraryDelta = (count: number, seat = "A") => { player(after, seat).lib_n = Number(player(before, seat).lib_n) - count; };
  const event = (c: string, data: Row = {}, a = "A") => after.events.push({
    c, pub: true, id: after.events.length + 1, s: title ?? c, a, ...data,
  });
  const motion = (kind: string, facts: Row) => ({ motion: { v: 1, kind, ...facts } });
  const entry = (card: Row, seat = "A", from?: string) => ({
    entry_cues: { v: 1, cards: [{ seat, ref: card.id, ...(from ? { from } : {}) }] },
  });
  const face = (cid: string, scryfall_id: string, n: string, t: string, m: string, mv: number): Row =>
    ({ cid, printing: { scryfall_id }, n, t, m, mv, id: "A980", owner: "A", ctl: "A" });
  const greaves = face("ca204b66", "047de2fe-6fc1-40c5-98d4-6203b4a83445", "Lightning Greaves", "Artifact — Equipment", "{2}", 2);
  const bears = { ...face("14c8f55d", "10c845b8-40f1-44df-9e91-dab7606f6271", "Grizzly Bears", "Creature — Bear", "{1}{G}", 2), p: 2, q: 2 };
  const plains = face("bc71ebf6", "00293ce4-3475-4064-8510-9e8c02faf3bf", "Plains", "Basic Land — Plains", "", 0);
  const battle = face("4b1874af", "8fed056f-a8f5-41ec-a7d2-a80a238872d1", "Invasion of Zendikar", "Battle — Siege", "{3}{G}", 4);
  const reverse = { ...battle, n: "Awakened Skyclave", face: 1, t: "Creature — Elemental", m: "", p: 4, q: 4 };
  const swords = face("b1544f21", "04e0738b-b856-401e-8b41-096e2c48cf96", "Swords to Plowshares", "Instant", "{W}", 1);
  const wrath = face("34515b16", "0619d670-7b53-4185-a25d-2fab5db1aab5", "Wrath of God", "Sorcery", "{2}{W}{W}", 4);
  const farewell = face("4eb813fd", "0050b693-7bad-4c0c-baca-0186d153ce2e", "Farewell", "Sorcery", "{4}{W}{W}", 6);
  const cards = [greaves, swords, wrath, farewell].map((card, i) => ({ ...card, id: "A" + (981 + i) }));
  const creature = (seat = "A") => rows(before, "bf", seat).find(card =>
    /Creature/.test(String(card.t ?? base.definitions[String(card.cid)]?.t)) && !card.at && !card.fd && !card.tok);
  const unit = creature()!;
  function permanent(card: Row, seat = "A", replace?: Row) {
    for (const frame of [before, after]) {
      if (replace) take(frame, "bf", replace, seat);
      add(frame, "bf", { ...card }, seat);
    }
    return card;
  }
  const activation = (source: Row, label: string) => ({
    id: "S970", kind: "activated_ability", ctl: source.ctl, n: source.n, cid: source.cid, label,
    ...(source.printing ? { printing: source.printing } : {}),
    trace: { source: { ref: source.id, label: source.n } },
  });
  const grenzo = () => activation(permanent({
    ...printed("Grenzo, Dungeon Warden", "a374f99e", "A986"), p: 2, q: 2,
  }), "Put the bottom card of your library into your graveyard.");
  function tokens() {
    const elspeth = permanent({
      ...printed("Elspeth Tirel", "5f815e69", "A986"), ctr: { loyalty: 2 },
    }, "A", unit);
    before.state.stack = [activation(elspeth, "Create three 1/1 white Soldier creature tokens.")];
    const source = { v: 1, kind: "ability", label: elspeth.n };
    const soldiers: Row[] = [1, 2, 3].map(i => ({
      ...printed("Soldier", "eac25f12", "A98" + i), tok: 1, p: 1, q: 1, t: "Token Creature — Soldier",
    }));
    soldiers.forEach(token => add(after, "bf", token));
    event("token.create", { source });
    event("stack.resolve", { source, ...motion("stack", { ref: "S970" }),
      entry_cues: { v: 1, cards: soldiers.map(card => ({ ref: card.id, seat: "A" })) } });
  }
  function bulkGraveyard() {
    // Public singleton spells and repeated basic lands. Reserve room for
    // the battlefield, commander and hand even with an empty library.
    const singles = ["Doom Blade", "Counterspell", "Revitalize", "Myr Battlesphere", "Serra Angel",
      "Lithoform Engine", "Cataclysmic Gearhulk", "Karmic Guide", "Champion of Wits", "Curator of Mysteries",
      "Phantasmal Image", "Commander's Sphere", "Fellwar Stone", "Mind Stone", "Sol Ring", "Universal Automaton",
      "Muzzio, Visionary Architect", "Emry, Lurker of the Loch", "Master Transmuter", "Elspeth Tirel",
      "Darksteel Myr", "Lightning Greaves", "Swords to Plowshares", "Wrath of God", "Farewell"];
    const basics = ["Plains", "Island", "Swamp"];
    const pile = Array.from({ length: 85 }, (_, i) => {
      const name = i % 3 === 0 && singles.length ? singles.pop()! : basics[(i + Math.floor(i / 3)) % 3];
      return lookup ? lookup(name, "A" + (700 + i)) : { ...plains, id: "A" + (700 + i) };
    });
    for (const frame of [before, after]) {
      const other = rows(frame, "bf").length + rows(frame, "cmd").length + Number(player(frame).hand_n);
      player(frame).lib_n = Math.max(0, 100 - pile.length - other);
    }
    return pile;
  }
  const spell = (card: Row, targets: JsonValue[] = []) => ({
    ...card, id: "S970", ctl: card.ctl ?? "A", kind: "spell", label: card.n, trace: { origin: "hand" },
    ...(targets.length ? { targets } : {}),
  });
  function resolve(card: Row, zone: string, targets: JsonValue[] = []) {
    before.state.stack = [spell(card, targets)];
    add(after, zone, card);
    event(id === "fizzle" ? "stack.counter" : "stack.resolve", { ...motion("stack", { ref: "S970", arrival: { seat: "A", zone, ref: card.id },
      ...(id === "fizzle" ? { did_not_resolve: true } : {}) }), ...(zone === "bf" ? entry(card) : {}) });
  }
  function copy() {
    const engine = permanent({ ...printed("Lithoform Engine", "0bf299da", "A986"), tap: 1 });
    const original = spell(swords, [creature("B")!.id]);
    const effect = activation(engine, "Copy target instant or sorcery spell you control.");
    before.state.stack = [{ ...effect, id: "S972", targets: ["S970"] }, original];
    after.state.stack = [{ ...original, kind: "spell_copy", id: "S971", targets: [creature("C")!.id],
      trace: { copied: true, source: { ref: "S970", label: swords.n } } }, original];
    event("stack.copy", motion("stack", { ref: "S971" }));
    event("stack.resolve", motion("stack", { ref: "S972" }));
  }
  function counter() {
    const response: Row = { ...printed("Counterspell", "cc187110", "B986", "B"), t: "Instant", m: "{U}{U}" };
    before.state.stack = [{ ...spell(response, ["S970"]), id: "S971" }, spell(swords, [creature("B")!.id])];
    add(after, "gy", swords);
    add(after, "gy", response, "B");
    event("stack.counter", motion("stack", { ref: "S970", arrival: { seat: "A", zone: "gy", ref: swords.id } }), "B");
    event("stack.resolve", motion("stack", { ref: "S971", arrival: { seat: "B", zone: "gy", ref: response.id } }), "B");
  }
  function lifeChange() {
    const drain = id === "drain", instant = id === "restore";
    const card = instant ? printed("Revitalize", "b1385b03", "A986")
      : drain ? printed("Zulaport Cutthroat", "76b003e0", "A986")
      : printed("Blossoming Sands", "45429b2c", "A986");
    const source = { v: 1, kind: instant ? "spell" : "ability", label: card.n };
    const gain = instant ? 3 : 1;
    const losses = { B: 1, C: 1, D: 1 };
    if (instant) {
      before.state.stack = [spell(card)];
    } else {
      const label = drain ? "Each opponent loses 1 life and you gain 1 life." : "You gain 1 life.";
      const trigger: Row = { ...activation(card, label), kind: "triggered_ability" };
      if (id === "life-fallback") {
        // The land was destroyed in response. Its trigger remains on the
        // stack, but there is no longer a live source for the projector.
        delete trigger.trace;
        for (const view of [before, after]) add(view, "gy", card);
      } else if (drain) {
        permanent({ ...card, p: 1, q: 1 });
        // The death that triggered Cutthroat preceded this resolution.
        for (const view of [before, after]) add(view, "gy", bears);
      } else {
        permanent({ ...card, tap: 1 });
      }
      before.state.stack = [trigger];
    }
    player(after).life = Number(player(before).life) + gain;
    if (drain) for (const [seat, loss] of Object.entries(losses)) {
      player(after, seat).life = Number(player(before, seat).life) - loss;
    }
    event("effect.life", {
      source, life_cues: { v: 1, gains: { A: gain }, losses: drain ? losses : {} },
      ...(drain ? motion("opponent_loss", { losses }) : {}),
      s: drain ? "Each opponent lost 1 life and A gained 1 life." : "A gained " + gain + " life.",
    });
    if (instant) {
      libraryDelta(1);
      add(after, "hand", greaves);
      event("card.draw", { ...motion("draw", { count: 1, ref: greaves.id }), s: "A drew a card." });
      add(after, "gy", card);
    }
    event("stack.resolve", { source, s: "Resolved " + String(card.n) + ".", ...motion("stack", {
      ref: "S970", ...(instant ? { arrival: { seat: "A", zone: "gy", ref: card.id } } : {}),
    }) });
  }
  const publicFace = ({ id, n, cid, printing }: Row) => ({ id, n, cid, ...(printing ? { printing } : {}) });
  function lethal(card: Row, seat: string, attacker?: Row) {
    take(after, "bf", card, seat);
    add(after, "gy", { ...card, incarnation: Number(card.incarnation ?? 1) + 1 }, seat);
    event("permanent.destroyed", {
      a: null, cards: (attacker ? [card, attacker] : [card]).map(publicFace),
      ...motion("depart", { ref: card.id, seat, to: "gy" }),
    });
  }
  function combatDeath() {
    const attacker: Row = { ...printed("Jor Kadeen, the Prevailer", "7c4dbaa8", "A984"),
      p: 5, q: 4, k: ["Metalcraft", "First strike"], atk: "B", tap: 1 };
    const blocker = { ...bears, id: "B985", owner: "B", ctl: "B" };
    permanent(attacker);
    permanent(blocker, "B");
    const turn = { seq: 7, number: 7, phase: "combat", active: "A", priority: "A" };
    before.state.turn = { ...turn, step: "declare_blockers" };
    after.state.turn = { ...turn, step: "combat_damage" };
    const atk = { A984: "B" };
    before.state.combat = { atk, blk: { A984: [blocker.id] }, damage_step: 0, first_strike_step: 0 };
    after.state.combat = { atk, blk: { A984: [] }, damage_step: 1, first_strike_step: 1 };
    // The sole recipient died. The projector names both participants but
    // cannot issue a hits receipt for a card that has left the battlefield.
    event("combat.damage", { a: null, cards: [attacker, blocker].map(publicFace),
      s: "Grizzly Bears took 5 combat damage." });
    lethal(blocker, "B", attacker);
    event("state.creatures_died", { a: null, cards: [publicFace(blocker)] });
  }
  function blast() {
    const act = printed("Blasphemous Act", "7a2484a9", "A969");
    const hydra = printed("Primordial Hydra", "1c36ed3a", "C986", "C");
    for (const view of [before, after]) {
      view.definitions[String(hydra.cid)] = { cid: hydra.cid, n: hydra.n, p: "0", q: "0" };
      add(view, "bf", { ...hydra, t: "Creature — Hydra", p: 20, q: 20, ctr: { "+1/+1": 20 },
        k: ["Double", "Trample"], ...(view === after ? { dmg: 13 } : {}) }, "C");
    }
    // The Elf fixture has two Elves on the field and none in the graveyard.
    const abomination = rows(before, "bf", "B").find(card => card.n === "Abomination of Llanowar");
    if (abomination) abomination.p = abomination.q = 2;
    const bodies = ["A", "B", "C", "D"].flatMap(seat => rows(before, "bf", seat)
      .filter(card => String(card.t).includes("Creature")).map(card => ({ seat, card })));
    const hits = bodies.map(({ card }) => ({ recipient: { kind: "card", ref: card.id }, amount: 13 }));
    const source = { v: 1, kind: "spell", label: act.n };
    before.state.stack = [spell(act)];
    add(after, "gy", act);
    event("effect.damage.fixed_set", { source, ...motion("effect_damage", { hits }) });
    event("stack.resolve", { source, ...motion("stack", {
      ref: "S970", arrival: { seat: "A", zone: "gy", ref: act.id },
    }) });
    const dead = bodies.filter(({ card }) => card.id !== hydra.id);
    for (const { seat, card } of dead) lethal(card, seat);
    event("state.creatures_died", { a: null, cards: dead.slice(0, 4).map(({ card }) => publicFace(card)) });
  }
  function removal() {
    const mass = id === "sweep" || id === "banish";
    const to = id === "exile" || id === "banish" ? "ex" : "gy";
    const source = id === "destroy" ? printed("Doom Blade", "59e7f2ae", "A986")
      : id === "exile" ? swords : id === "banish" ? farewell : wrath;
    if (id === "sweep") permanent({
      ...printed("Darksteel Myr", "f90fe86c", "D986", "D"), t: "Artifact Creature — Myr",
      p: 0, q: 1, k: ["Indestructible"],
    }, "D");
    const targets: JsonValue[] = [];
    for (const seat of mass ? ["A", "B", "C", "D"] : ["B"]) {
      const bodies = rows(before, "bf", seat).filter(card => String(card.t).includes("Creature"));
      const chosen = bodies.find(card => !list(card.colors).includes("B"));
      for (const card of mass ? bodies : chosen ? [chosen] : []) {
        if (to === "gy" && list(card.k).includes("Indestructible")) continue;
        if (!mass) targets.push(card.id);
        take(after, "bf", card, seat);
        add(after, to, { ...card, incarnation: Number(card.incarnation ?? 1) + 1 }, seat);
        event(to === "ex" ? "permanent.exile" : "permanent.destroyed", {
          ...motion("depart", { ref: card.id, seat, to }), source: { v: 1, kind: "spell", label: source.n },
        });
        if (id === "exile") {
          const gained = Math.max(0, Number(card.p ?? 0));
          player(after, seat).life = Number(player(before, seat).life) + gained;
          if (gained) event("effect.life", {
            source: { v: 1, kind: "spell", label: source.n },
            life_cues: { v: 1, gains: { [seat]: gained }, losses: {} },
            s: seat + " gained " + gained + " life.",
          });
        }
      }
    }
    resolve(source, "gy", targets);
  }
  return { before, after, player, rows, set, add, take, libraryDelta, event, motion, entry, greaves, bears,
    plains, battle, reverse, swords, cards, creature, unit, spell, resolve, grenzo, tokens, copy, counter,
    removal, bulkGraveyard, printed, combatDeath, blast, lifeChange };
}
