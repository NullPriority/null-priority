import { list, record } from "../../choices.ts";
import type { JsonValue } from "../../generated/protocol.ts";
import type { ProjectedView } from "../../protocol.ts";

type Row = Record<string, JsonValue>;
const library = "Library and hand", field = "Battlefield", stack = "Stack", piles = "Public zones";
const examples = [
  [library, "draw", "Draw three into your hand"],
  [library, "remote-draw", "Opponent draws under sleeves"],
  [library, "mill", "Mill three cards"],
  [library, "top-exile", "Exile the top card"],
  [library, "top-exile-many", "Exile four from the library"],
  [library, "opponents-exile", "Exile the top of each opponent’s library"],
  [library, "search-hand", "Search the library into hand"],
  [library, "tuck", "Return a permanent to the library"],
  [library, "put-back", "Put a card from hand into the library"],
  [library, "discard", "Discard a card"],
  [library, "search", "Find a permanent in the library"],
  [library, "bottom", "Bottom card to graveyard"],
  [library, "bottom-rise", "Bottom card through graveyard to battlefield"],
  [field, "land", "Play a land from hand"],
  [field, "land-top", "Play a revealed land from the library"],
  [field, "land-remote", "Opponent plays a land"],
  [field, "battle", "Resolve a Battle"],
  [field, "siege-exile", "Exile a defeated Siege"],
  [field, "siege-cast", "Cast the transformed Siege from exile"],
  [field, "siege-return", "Resolve the transformed creature"],
  [field, "quick", "Cast and resolve in one update"],
  [field, "commander", "Commander arrives"],
  [field, "tokens", "Create a token group"],
  [field, "equip", "Move equipment onto a creature"],
  [field, "control", "Change a permanent’s controller"],
  [field, "tap", "Tap a permanent"],
  [field, "untap", "Untap a permanent"],
  [field, "enhance", "Add a +1/+1 counter"],
  [field, "restore", "Gain life"],
  [stack, "cast", "Cast a spell from hand"],
  [stack, "cast-exile", "Cast a spell from exile"],
  [stack, "cast-grave", "Cast a spell from the graveyard"],
  [stack, "cast-command", "Cast a commander"],
  [stack, "cast-top", "Cast the revealed top card"],
  [stack, "ability", "Activate an ability"],
  [stack, "copy", "Copy a spell"],
  [stack, "resolve", "Resolve a spell to the graveyard"],
  [stack, "counter", "Counter a spell"],
  [stack, "fizzle", "Spell loses its target"],
  [piles, "raise", "Graveyard to battlefield"],
  [piles, "blink", "Exile to battlefield"],
  [piles, "grave-exile", "Exile an entire graveyard"],
  [piles, "recover", "Graveyard to hand"],
  [piles, "command", "Return a commander from exile"],
  [piles, "bounce", "Return a permanent to hand"],
  [piles, "remote-bounce", "Return to an opponent’s concealed hand"],
  [piles, "sacrifice", "Sacrifice a permanent"],
  [piles, "death", "Creature dies from lethal damage"],
  [piles, "destroy", "Destroy one permanent"],
  [piles, "sweep", "Destroy creatures across the table"],
  [piles, "exile", "Exile one permanent"],
  [piles, "banish", "Exile multiple permanents"],
] as const;

export const cardMotionCases = examples.map(([group, id, title]) => ({
  group, id, title, durationMs: ["sweep", "banish", "commander", "search", "battle", "quick", "raise", "blink"].includes(id) ? 2650 : 1900,
}));

// Build two projected observations. No effects, audio, or DOM are invoked
// here. The table consumes these through the same planners as a live delta.
export function cardMotionFrames(id: string, base: ProjectedView): [ProjectedView, ProjectedView] {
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
    c, pub: true, id: after.events.length + 1, s: examples.find(row => row[1] === id)?.[2] ?? c, a, ...data,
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
  const spell = (card: Row, kind = "spell") => ({ ...card, id: "S970", kind, ctl: "A", trace: { origin: "hand" } });
  function resolve(card: Row, zone: string, code = "stack.resolve") {
    before.state.stack = [spell(card)];
    add(after, zone, card);
    event(code, { ...motion("stack", { ref: "S970", arrival: { seat: "A", zone, ref: card.id },
      ...(id === "fizzle" ? { did_not_resolve: true } : {}) }), ...(zone === "bf" ? entry(card) : {}) });
  }
  switch (id) {
    case "remote-draw":
    case "draw": {
      const seat = id === "draw" ? "A" : "B";
      libraryDelta(3, seat);
      for (const card of cards.slice(0, 3)) {
        if (seat === "A") add(after, "hand", card);
        else player(after, seat).hand_n = Number(player(after, seat).hand_n) + 1;
        event("card.draw", motion("draw", { count: 1, ...(seat === "A" ? { ref: card.id } : {}) }), seat);
      }
      break;
    }
    case "top-exile":
    case "top-exile-many":
    case "mill": {
      const count = id === "mill" ? 3 : id === "top-exile" ? 1 : 4;
      libraryDelta(count);
      for (const card of cards.slice(0, count)) {
        add(after, id === "mill" ? "gy" : "ex", card);
        if (id !== "mill") event("zone.move", motion("pile_move", { seat: "A", from: "lib", to: "ex" }));
      }
      if (id === "mill") event("card.mill", motion("mill", { seat: "A", count }));
      break;
    }
    case "opponents-exile":
      for (const seat of ["B", "C", "D"]) {
        libraryDelta(1, seat);
        add(after, "ex", { ...swords, id: seat + "981", owner: seat, ctl: seat }, seat);
      }
      event("library.opponents_exile_top", motion("library_exile", { counts: { B: 1, C: 1, D: 1 } }));
      break;
    case "tuck":
      take(after, "bf", unit);
      libraryDelta(-1);
      event("zone.move", motion("tuck", { seat: "A", ref: unit.id }));
      break;
    case "put-back":
      add(before, "hand", greaves);
      libraryDelta(-1);
      event("zone.move", motion("pile_move", { seat: "A", from: "hand", to: "lib" }));
      break;
    case "search-hand":
      add(after, "hand", greaves);
      libraryDelta(1);
      event("library.search", motion("pile_move", { seat: "A", from: "lib", to: "hand", count: 1 }));
      break;
    case "discard":
    case "recover": {
      const [from, to] = id === "discard" ? ["hand", "gy"] : ["gy", "hand"];
      add(before, from, swords);
      add(after, to, swords);
      event("zone.move", motion("pile_move", { seat: "A", from, to }));
      break;
    }
    case "bottom":
    case "bottom-rise": {
      libraryDelta(1);
      const to = id === "bottom" ? "gy" : "bf";
      const card = { ...bears, id: "A981" };
      add(after, to, card);
      event("zone.move", motion("library_graveyard", { ref: card.id, seat: "A", to }));
      event("stack.resolve", { s: "Grenzo, Dungeon Warden moved the bottom card.", ...(to === "bf" ? entry(card) : {}) });
      break;
    }
    case "search":
      libraryDelta(1);
      add(after, "bf", greaves);
      event("library.search", entry(greaves, "A", "lib"));
      break;
    case "land":
    case "land-top":
    case "land-remote": {
      const seat = id === "land-remote" ? "B" : "A";
      const card = { ...plains, id: seat + "980", owner: seat, ctl: seat, tap: 0 };
      if (id === "land-top") { set(before, "known_top", [card]); player(before).public_top = true; libraryDelta(1); }
      else if (seat === "A") add(before, "hand", card);
      else player(before, seat).hand_n = Number(player(after, seat).hand_n) + 1;
      add(after, "bf", card, seat);
      event("land.play", { ...motion("land", { ref: card.id }), ...entry(card, seat) }, seat);
      break;
    }
    case "battle": resolve({ ...battle, ctr: { defense: 3 }, protect: "B" }, "bf"); break;
    case "siege-exile":
      add(before, "bf", { ...battle, protect: "B" });
      add(after, "ex", battle);
      event("zone.move", motion("depart", { ref: battle.id, seat: "A", to: "ex" }));
      break;
    case "siege-cast":
      add(before, "ex", battle);
      after.state.stack = [{ ...spell(reverse), trace: { origin: "exile" } }];
      event("stack.cast", motion("stack", { ref: "S970" }));
      break;
    case "siege-return":
      resolve(reverse, "bf");
      before.state.stack = [{ ...spell(reverse), trace: { origin: "exile" } }];
      break;
    case "quick":
      add(before, "hand", greaves);
      add(after, "bf", greaves);
      event("stack.cast", motion("stack", { ref: "S970" }));
      event("stack.resolve", { ...motion("stack", { ref: "S970" }), ...entry(greaves) });
      break;
    case "commander": {
      const card = rows(before, "cmd")[0] ?? { ...unit, id: "A980" };
      take(before, "cmd", card);
      take(after, "cmd", card);
      resolve({ ...card, cmd: 1 }, "bf");
      break;
    }
    case "tokens": {
      const tokens = [1, 2, 3].map(i => ({ ...unit, id: "A98" + i, tok: 1 }));
      tokens.forEach(token => add(after, "bf", token));
      event("token.create", { entry_cues: { v: 1, cards: tokens.map(card => ({ ref: card.id, seat: "A" })) } });
      break;
    }
    case "control":
      take(after, "bf", unit);
      add(after, "bf", { ...unit, ctl: "B", owner: "A" }, "B");
      event("control.change", motion("transfer", { ref: unit.id, from: { seat: "A", zone: "bf" }, to: { seat: "B", zone: "bf" } }));
      break;
    case "equip":
      add(before, "bf", greaves);
      add(after, "bf", { ...greaves, at: unit.id });
      event("permanent.attach");
      break;
    case "tap":
    case "untap":
    case "enhance": {
      const target = rows(after, "bf").find(c => c.id === unit.id)!;
      if (id === "enhance") {
        target.ctr = { ...record(unit.ctr), "+1/+1": Number(record(unit.ctr)["+1/+1"] ?? 0) + 1 };
        event("counter.add");
      } else {
        unit.tap = Number(id === "untap");
        target.tap = Number(id === "tap");
        event(id === "tap" ? "permanent.tap" : "permanent.untap");
      }
      break;
    }
    case "restore":
      player(after).life = Number(player(before).life) + 4;
      event("life.gain");
      break;
    case "cast":
      add(before, "hand", swords);
      after.state.stack = [spell(swords)];
      event("stack.cast", motion("stack", { ref: "S970" }));
      break;
    case "cast-exile":
    case "cast-grave":
    case "cast-top":
    case "cast-command": {
      const [zone, origin] = id === "cast-exile" ? ["ex", "exile"] : id === "cast-grave" ? ["gy", "graveyard"]
        : id === "cast-top" ? ["known_top", "library"] : ["cmd", "command"];
      const card = zone === "cmd" ? rows(before, "cmd")[0] ?? { ...unit, id: "A980", cmd: 1 } : swords;
      if (zone === "cmd") { take(before, zone, card); take(after, zone, card); }
      if (zone === "known_top") { player(before).public_top = true; libraryDelta(1); }
      add(before, zone, card);
      after.state.stack = [{ ...spell(card), trace: { origin } }];
      event("stack.cast", motion("stack", { ref: "S970" }));
      break;
    }
    case "copy":
      before.state.stack = [spell(swords)];
      after.state.stack = [{ ...spell(swords, "spell_copy"), id: "S971", trace: { copied: true, source: { ref: "S970", label: swords.n } } }, spell(swords)];
      event("stack.copy", motion("stack", { ref: "S971" }));
      break;
    case "ability":
      after.state.stack = [{ ...spell(unit, "activated_ability"), trace: { source: { ref: unit.id } } }];
      event("stack.activate", motion("stack", { ref: "S970" }));
      break;
    case "resolve":
    case "counter":
    case "fizzle": resolve(swords, "gy", id === "resolve" ? "stack.resolve" : "stack.counter"); break;
    case "command":
    case "raise":
    case "blink": {
      const from = id === "raise" ? "gy" : "ex", to = id === "command" ? "cmd" : "bf";
      const card = id === "command" ? rows(after, "cmd")[0] ?? { ...unit, cmd: 1, id: "A980" } : greaves;
      if (id === "command") { take(before, "cmd", card); take(after, "cmd", card); }
      add(before, from, card);
      add(after, to, card);
      event(id === "command" ? "state.commander_zone" : "zone.move", {
        ...motion("transfer", { ref: card.id, from: { seat: "A", zone: from }, to: { seat: "A", zone: to } }),
        ...(to === "bf" ? entry(card) : {}),
      });
      break;
    }
    case "grave-exile":
      set(before, "gy", cards);
      set(after, "gy", []);
      cards.forEach(card => add(after, "ex", card));
      event("effect.public_zone_move_set", motion("transfer_set", {
        from: "gy", to: "ex", cards: cards.map(card => ({ seat: "A", ref: card.id })),
      }));
      break;
    case "bounce":
    case "remote-bounce": {
      const seat = id === "bounce" ? "A" : "B", card = creature(seat)!;
      take(after, "bf", card, seat);
      if (seat === "A") add(after, "hand", card);
      else player(after, seat).hand_n = Number(player(before, seat).hand_n) + 1;
      event("permanent.return_to_owner_hand", { return_cues: { v: 1, cards: [{ ref: card.id, seat }] } });
      break;
    }
    case "death":
    case "sacrifice":
      take(after, "bf", unit);
      add(after, "gy", unit);
      if (id === "sacrifice") event("zone.move", motion("depart", { ref: unit.id, seat: "A", to: "gy" }));
      event(id === "sacrifice" ? "cost.sacrifice" : "state.creatures_died", { cards: [unit] });
      break;
    case "destroy":
    case "exile":
    case "sweep":
    case "banish": {
      const to = id === "exile" || id === "banish" ? "ex" : "gy";
      const source = id === "exile" ? swords : id === "banish" ? farewell : wrath;
      for (const seat of id === "sweep" || id === "banish" ? ["A", "B", "C", "D"] : ["B"]) {
        const card = creature(seat);
        if (!card) continue;
        take(after, "bf", card, seat);
        add(after, to, card, seat);
        event(to === "ex" ? "permanent.exile" : "permanent.destroyed", {
          ...motion("depart", { ref: card.id, seat, to }), source: { v: 1, kind: "spell", label: source.n },
        });
      }
      resolve(source, "gy");
      break;
    }
    default: throw new Error("Unknown card motion " + id);
  }
  return [before, after];
}
