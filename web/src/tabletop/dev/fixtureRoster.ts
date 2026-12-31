import type { ProjectedView } from "../../protocol.ts";
import type { JsonValue } from "../../generated/protocol.ts";

type Row = Record<string, JsonValue>;
type Deck = { name: string; commander: string[]; lands: string[]; creatures: string[]; support: string[]; hand: string[] };
type Roster = { cards: Record<string, Row>; decks: Record<string, Deck> };
declare const __AUDIT_TABLES__: Roster;
const localRoster = import.meta.env?.DEV
  ? Object.values(import.meta.glob<Roster>("../../../../local/interaction-audit/contexts.json", { eager: true, import: "default" }))[0]
  : undefined;
const roster: Roster | undefined = typeof __AUDIT_TABLES__ !== "undefined" && __AUDIT_TABLES__.cards
  ? __AUDIT_TABLES__ : localRoster;
export const reviewCardsReady = Boolean(roster?.cards && roster.decks);
const record = (value: JsonValue | undefined): Row => value && !Array.isArray(value) && typeof value === "object" ? value : {};
const list = (value: JsonValue | undefined): JsonValue[] => Array.isArray(value) ? value : [];
const archetypes = ["dungeon", "elves", "soldiers", "artifacts", "dragons", "exile", "graveyard", "counters"];

function deckFor(id: string) {
  if (/dungeon|initiative|sacrifice|grave-pair/.test(id)) return "dungeon";
  if (/token|attack|combat|myriad|map|battle|balor|fight/.test(id)) return "soldiers";
  if (/artifact|stonehewer|payment|cost|attachment|mana|equipment|vocabulary/.test(id)) return "artifacts";
  if (/grave|return|mill|surveil|bottom/.test(id)) return "graveyard";
  if (/exile|permission|resolution|manifest|search/.test(id)) return "exile";
  if (/counter|land|trigger|distribution|quantity/.test(id)) return "counters";
  return "elves";
}

export function reviewFace(name: string, ref: string, seat = "A"): Row {
  const row = roster?.cards[name];
  if (!row) throw new Error("Missing public card for the review table: " + name);
  return { ...row, id: ref, owner: seat, ctl: seat, incarnation: 1 };
}

// Add presentation context to a *copy* of a projected test view. Keep the
// current stack, issued form, legal values, and all references intact. Never
// inspect another player's library or materialize a concealed hand.
export function supplementTable(view: ProjectedView, id: string, crowded: boolean): ProjectedView {
  if (!roster) return view;
  const local = view.principal.startsWith("pilot:") ? view.principal.slice(6) : "";
  const owner = view.decision?.actor || local || "A";
  const deckNames = [deckFor(id), ...archetypes.filter(x => x !== deckFor(id))];
  const seats = Object.keys(record(view.state.players)).sort((a,b) => Number(b === owner) - Number(a === owner));
  const players: Row = {};
  const definitions = { ...view.definitions };
  const untouched = id === "scene/mulligan" || id === "scene/cleanup" || id === "scene/overflow";
  const refs = new Set<string>();
  function issued(x: unknown) {
    if (typeof x === "string") refs.add(x);
    else if (x && typeof x === "object") Object.values(x).forEach(issued);
  }
  issued(view.decision);
  function make(name: string, ref: string, seat: string): Row {
    const face = reviewFace(name, ref, seat);
    definitions[String(face.cid)] = roster!.cards[name];
    return face;
  }
  seats.forEach((seat, index) => {
    const row = record(record(view.state.players)[seat]);
    if (row.in === 0) { players[seat] = row; return; }
    const deck = roster.decks[deckNames[index % deckNames.length]];
    const bf = list(row.bf).map(record);
    const hand = list(row.hand).map(record);
    const originalNames = new Set([...bf,...hand].map(x => x.n));
    const spells = [...deck.hand, ...deck.support.slice(1), ...deck.creatures.slice(2)];
    const additions = [
      ...deck.creatures.slice(0, crowded ? 5 : Math.max(0, 2 - bf.filter(x => String(x.t).includes("Creature")).length)),
      ...deck.support.slice(0, crowded ? 3 : 1),
      ...deck.lands.slice(0, crowded ? 5 : Math.max(0, 4 - bf.filter(x => String(x.t).includes("Land")).length)),
    ];
    const supplement = untouched && !crowded ? [] : additions.filter(n => !originalNames.has(n)).map((name, i) =>
      make(name, `review-${seat}-board-${i}`, seat));
    const projected: Row = {
      ...row, name: row.name ?? "Seat " + seat, life: row.life ?? 40, in: row.in ?? 1,
      lib_n: row.lib_n ?? 84, hand_n: row.hand_n ?? 7,
      bf: [...bf.map(c => {
        if (c.fd || c.cid !== "00000000") return c;
        const name = c.n === "Generic Bound Plains" ? "Plains" : c.n === "Generic Bound Body" ? "Grizzly Bears" : "";
        return name ? { ...c, ...make(name, String(c.id), seat) } : c;
      }), ...supplement],
    };
    const cmd = list(row.cmd).map(record);
    projected.cmd = cmd.length ? cmd.map(c => !c.fd && c.n === "Generic Bound Commander"
      ? { ...c, ...make(deck.commander[0], String(c.id), seat) } : c)
      : [{ ...make(deck.commander[0], `review-${seat}-cmd`, seat), cmd: 1 }];
    if (seat === local && view.principal === "pilot:" + seat) {
      const base = hand.length || row.hand_n !== undefined ? hand :
        [...spells.slice(0,5), ...deck.lands.slice(-2)].map((n,i) => make(n,`review-${seat}-hand-${i}`,seat));
      const illustrative = [...spells.slice(0, 5),...deck.lands.slice(-2)];
      const plain = base.filter(c => c.n === "Plains" || c.n === "Generic Bound Plains").length;
      projected.hand = base.map((c, i) => {
        if (c.fd || c.n === "?" || !c.id) return c;
        const filler = c.n === "Generic Bound Plains" || (plain > 3 && c.n === "Plains");
        if (!filler) return c;
        const playable = refs.has(String(c.id)) || refs.has("play-land:" + c.id);
        const name = playable ? "Plains" : illustrative[i % illustrative.length];
        return make(name, String(c.id), seat);
      });
      projected.hand_n = base.length;
    }
    players[seat] = projected;
  });
  const inOrder = Object.fromEntries(Object.keys(record(view.state.players)).map(seat => [seat, players[seat]]));
  // The browser fixtures use plain placeholders outside play too (including
  // public previews). Bind those display labels to the same printed card.
  // IDs, costs, command names and available option values are never rewritten.
  function display(value: JsonValue, key = ""): JsonValue {
    if (Array.isArray(value)) return value.map(entry => display(entry));
    if (typeof value === "string" && ["label", "prompt", "title", "detail"].includes(key)) {
      return value.replaceAll("Generic Bound Plains", "Plains").replaceAll("Generic Bound Body", "Grizzly Bears");
    }
    if (value === null || typeof value !== "object" || value.fd || value.n === "?" || value.tok) return value;
    const name = value.n === "Generic Bound Plains" ? "Plains" :
      value.n === "Generic Bound Body" ? "Grizzly Bears" : null;
    if (name && value.cid === "00000000") {
      const source = roster!.cards[name];
      definitions[String(source.cid)] = source;
      return { ...value, ...source };
    }
    return Object.fromEntries(Object.entries(value).map(([k,v]) => [k, display(v,k)]));
  }
  const state = record(display({ ...view.state, players: inOrder }));
  const decision = display(view.decision as unknown as JsonValue) as unknown as ProjectedView["decision"];
  return { ...view, definitions, state, decision };
}

export function normalizeCardFaces(view: ProjectedView): ProjectedView {
  if (!roster) return view;
  const known = new Map(Object.values(roster.cards).map(face => [String(face.cid)+"/"+String(face.face??0),face]));
  const defs = { ...view.definitions };
  function enrich(v: JsonValue): JsonValue {
    if (Array.isArray(v)) return v.map(enrich);
    if (v === null || typeof v !== "object") return v;
    if (v.fd || v.tok || v.n === "?") return v;
    const face = v.cid && v.n && !v.printing ? known.get(String(v.cid)+"/"+String(v.face??0)) : null;
    if (face && (face.n === v.n || String(face.n).split(" // ").includes(String(v.n)))) {
      defs[String(face.cid)] = face;
      return { ...face, ...v };
    }
    return Object.fromEntries(Object.entries(v).map(([k,value]) => [k,enrich(value)]));
  }
  return { ...view, state: record(enrich(view.state)), definitions: defs };
}
