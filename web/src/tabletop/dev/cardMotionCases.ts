import { list, record } from "../../choices.ts";
import type { ProjectedView } from "../../protocol.ts";
import { scenario } from "./cardMotionScenarios.ts";
const library = "Library and hand", field = "Battlefield", stack = "Stack", piles = "Public zones";
const examples = [
  [library, "draw", "Draw three into your hand"],
  [library, "ponder", "Ponder draws one and leaves two known cards"],
  [library, "remote-draw", "Opponent draws under sleeves"],
  [library, "mill", "Mill three cards"],
  [library, "top-exile", "Exile the top card"],
  [library, "top-exile-many", "Exile four from the library"],
  [library, "opponents-exile", "Exile the top of each opponent’s library"],
  [library, "search-hand", "Search the library into hand"],
  [library, "search-shuffle", "Search into hand, then shuffle"],
  [library, "shuffle", "Shuffle away a known top card"],
  [library, "shuffle-remote", "Opponent shuffles a concealed library"],
  [library, "tuck", "Return a permanent to the library"],
  [library, "put-back", "Put a card on top and keep it known"],
  [library, "put-back-shuffle", "Return a card from hand and shuffle"],
  [library, "discard", "Discard a card"],
  [library, "discard-many", "Discard three cards"],
  [library, "remote-discard", "Opponent discards three cards"],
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
  [field, "tokens", "Elspeth Tirel creates three Soldiers"],
  [field, "equip", "Move equipment onto a creature"],
  [field, "control", "Change a permanent’s controller"],
  [field, "tap", "Tap a permanent"],
  [field, "untap", "Untap a permanent"],
  [field, "enhance", "Add a +1/+1 counter"],
  [field, "restore", "Gain 3 life and draw with Revitalize"],
  [field, "life-permanent", "Gain 1 life from Blossoming Sands"],
  [field, "life-fallback", "Gain life after Blossoming Sands leaves play"],
  [stack, "cast", "Cast a spell from hand"],
  [stack, "cast-remote", "Opponent casts a spell from hand"],
  [stack, "cast-exile", "Cast a spell from exile"],
  [stack, "cast-grave", "Cast a spell from the graveyard"],
  [stack, "cast-command", "Cast a commander"],
  [stack, "cast-top", "Cast the revealed top card"],
  [stack, "ability", "Activate Grenzo, Dungeon Warden"],
  [stack, "copy", "Copy a spell with Lithoform Engine"],
  [stack, "resolve", "Resolve a spell to the graveyard"],
  [stack, "counter", "Counterspell counters Swords to Plowshares"],
  [stack, "fizzle", "Spell loses its target"],
  [piles, "raise", "Graveyard to battlefield"],
  [piles, "blink", "Exile to battlefield"],
  [piles, "grave-exile", "Exile an entire graveyard"],
  [piles, "grave-exile-many", "Exile an 85-card graveyard"],
  [piles, "recover", "Graveyard to hand"],
  [piles, "remote-recover", "Graveyard to an opponent’s concealed hand"],
  [piles, "command", "Return a commander from exile"],
  [piles, "bounce", "Return a permanent to hand"],
  [piles, "remote-bounce", "Return to an opponent’s concealed hand"],
  [piles, "sacrifice", "Sacrifice a permanent"],
  [piles, "death", "Grizzly Bears die in combat"],
  [piles, "destroy", "Doom Blade destroys one creature"],
  [piles, "sweep", "Darksteel Myr survives Wrath of God"],
  [piles, "exile", "Exile one permanent"],
  [piles, "banish", "Exile multiple permanents"],
] as const;

export const cardMotionCases = examples.map(([group, id, title]) => ({
  group, id, title, durationMs: id === "grave-exile-many" ? 4100 :
    ["search-shuffle", "put-back-shuffle", "destroy", "exile", "counter", "sweep", "banish",
      "commander", "search", "battle", "quick", "raise", "blink", "ponder", "death", "restore", "life-permanent", "life-fallback"].includes(id) ? 2650 : 1900,
}));

// Build two projected observations. No effects, audio, or DOM are invoked
// here. The table consumes these through the same planners as a live delta.
export function cardMotionFrames(id: string, base: ProjectedView, lookup?: Parameters<typeof scenario>[3]): [ProjectedView, ProjectedView] {
  const { before, after, player, rows, set, add, take, libraryDelta, event, motion, entry,
    greaves, bears, plains, battle, reverse, swords, cards, creature, unit, spell, resolve, grenzo,
    tokens, copy, counter, removal, bulkGraveyard, printed, combatDeath, blast, lifeChange,
  } = scenario(base, id, examples.find(row => row[1] === id)?.[2], lookup);
  switch (id) {
    case "ponder": {
      // The pilot has already reordered three cards and declines to shuffle.
      // Other seats see only the draw and the public spell resolution.
      const pilot = before.principal === "pilot:A";
      if (pilot) {
        set(before, "known_top", cards.slice(0, 3));
        set(after, "known_top", cards.slice(1, 3));
        add(after, "hand", cards[0]);
      } else player(after).hand_n = Number(player(before).hand_n) + 1;
      libraryDelta(1);
      event("card.draw", motion("draw", { count: 1, ...(pilot ? { ref: cards[0].id } : {}) }));
      resolve(printed("Ponder", "02090581", "A986"), "gy");
      break;
    }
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
      if (before.principal === "pilot:A") set(after, "known_top", [unit]);
      event("zone.move", motion("tuck", { seat: "A", ref: unit.id }));
      break;
    case "shuffle-remote":
      event("library.shuffle", motion("shuffle", { seat: "B" }), "B");
      break;
    case "shuffle":
      set(before, "known_top", [greaves]);
      event("library.shuffle", motion("shuffle", { seat: "A" }));
      break;
    case "put-back-shuffle":
    case "put-back":
      add(before, "hand", greaves);
      libraryDelta(-1);
      event("zone.move", motion("pile_move", { seat: "A", from: "hand", to: "lib" }));
      if (id === "put-back") set(after, "known_top", [greaves]);
      else event("library.shuffle", motion("shuffle", { seat: "A" }));
      break;
    case "search-shuffle":
    case "search-hand":
      add(after, "hand", greaves);
      libraryDelta(1);
      event("library.search", motion("pile_move", { seat: "A", from: "lib", to: "hand", count: 1 }));
      if (id === "search-shuffle") event("library.shuffle", motion("shuffle", { seat: "A" }));
      break;
    case "discard":
    case "discard-many":
    case "remote-discard":
    case "remote-recover":
    case "recover": {
      const seat = id.startsWith("remote-") ? "B" : "A";
      const recover = id.endsWith("recover");
      const hand = recover ? after : before, grave = recover ? before : after;
      for (const face of id === "discard-many" || id === "remote-discard" ? cards.slice(0, 3) : [swords]) {
        const card = { ...face, owner: seat, ctl: seat, id: seat + String(face.id).slice(1) };
        if (seat === "A") add(hand, "hand", card);
        else player(hand, seat).hand_n = Number(player(hand, seat).hand_n) + 1;
        add(grave, "gy", card, seat);
        event(recover ? "zone.move" : "card.discard", motion("pile_move", {
          seat, from: recover ? "gy" : "hand", to: recover ? "hand" : "gy",
        }), seat);
      }
      break;
    }
    case "bottom":
    case "bottom-rise": {
      libraryDelta(1);
      const to = id === "bottom" ? "gy" : "bf";
      before.state.stack = [grenzo()];
      const card = { ...(to === "gy" ? greaves : bears), id: "A981" };
      add(after, to, card);
      event("zone.move", motion("library_graveyard", { ref: card.id, seat: "A", to }));
      event("stack.resolve", { ...motion("stack", { ref: "S970" }), s: "Grenzo, Dungeon Warden moved the bottom card.", ...(to === "bf" ? entry(card) : {}) });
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
    case "tokens": tokens(); break;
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
        // The dungeon capture has no printed stats in its definition row.
        if (unit.n === "Aarakocra Sneak") for (const view of [before, after]) {
          const cid = String(unit.cid);
          view.definitions[cid] = { ...view.definitions[cid], cid, n: unit.n, p: "1", q: "4" };
        }
        for (const stat of ["p", "q"]) {
          if (Number.isFinite(Number(unit[stat]))) target[stat] = Number(unit[stat]) + 1;
        }
        event("counter.add");
      } else {
        unit.tap = Number(id === "untap");
        target.tap = Number(id === "tap");
        event(id === "tap" ? "permanent.tap" : "permanent.untap");
      }
      break;
    }
    case "restore":
    case "life-permanent":
    case "life-fallback":
    case "drain": lifeChange(); break;
    case "cast-remote":
    case "cast": {
      const seat = id === "cast-remote" ? "B" : "A";
      if (seat === "A") add(before, "hand", swords);
      else player(before, seat).hand_n = Number(player(after, seat).hand_n) + 1;
      after.state.stack = [spell({ ...swords, owner: seat, ctl: seat }, [creature(seat === "A" ? "B" : "A")!.id])];
      event("stack.cast", motion("stack", { ref: "S970" }), seat);
      break;
    }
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
      after.state.stack = [{ ...spell(card, zone === "cmd" ? [] : [creature("B")!.id]), trace: { origin } }];
      event("stack.cast", motion("stack", { ref: "S970" }));
      break;
    }
    case "copy": copy(); break;
    case "ability":
      after.state.stack = [grenzo()];
      event("stack.activate", motion("stack", { ref: "S970" }));
      break;
    case "resolve":
      resolve(printed("Boros Charm", "2679d0dd", "A986"), "gy");
      for (const card of rows(after, "bf")) card.k = [...list(card.k), "Indestructible"];
      break;
    case "counter": counter(); break;
    case "fizzle": {
      const vanished = { ...bears, id: "B986", owner: "B", ctl: "B" };
      for (const view of [before, after]) add(view, "gy", vanished, "B");
      resolve(swords, "gy", [vanished.id]);
      break;
    }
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
    case "grave-exile-many": {
      const pile = id === "grave-exile" ? cards : bulkGraveyard();
      set(before, "gy", pile);
      set(after, "gy", []);
      set(after, "ex", [...rows(after, "ex"), ...pile.map(card => ({ ...card, incarnation: 2 }))]);
      event("effect.public_zone_move_set", motion("transfer_set", {
        from: "gy", to: "ex", cards: pile.map(card => ({ seat: "A", ref: card.id })),
      }));
      break;
    }
    case "bounce":
    case "remote-bounce": {
      const seat = id === "bounce" ? "A" : "B", card = creature(seat)!;
      take(after, "bf", card, seat);
      if (seat === "A") add(after, "hand", card);
      else player(after, seat).hand_n = Number(player(before, seat).hand_n) + 1;
      event("permanent.return_to_owner_hand", { return_cues: { v: 1, cards: [{ ref: card.id, seat }] } });
      break;
    }
    case "blast": blast(); break;
    case "combat-death":
    case "death": combatDeath(); break;
    case "sacrifice":
      take(after, "bf", unit);
      add(after, "gy", unit);
      event("zone.move", motion("depart", { ref: unit.id, seat: "A", to: "gy" }));
      event("cost.sacrifice", { cards: [unit] });
      break;
    case "destroy":
    case "exile":
    case "sweep":
    case "banish": removal(); break;
    default: throw new Error("Unknown card motion " + id);
  }
  return [before, after];
}
