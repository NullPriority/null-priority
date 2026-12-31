import { createRoot } from "react-dom/client";
import { ArtworkCardFace, type ArtworkFace } from "../../src/ArtworkCardFace.tsx";
import { CardInspector, CardTile } from "../../src/CardSurface.tsx";
import type { JsonValue } from "../../src/generated/protocol.ts";
import type { ProjectedView } from "../../src/protocol.ts";

const card: JsonValue = {
  id: "A1", cid: "2d8eba16", n: "Hanweir Militia Captain", face: 0,
  t: "Creature — Human Soldier", m: "{1}{W}", p: 6, q: 5, dmg: 2, tap: true,
  o: "At the beginning of your upkeep, if you control four or more creatures, transform Hanweir Militia Captain.",
  keywords: ["Flying"],
  ctr: { "+1/+1": 2, "+0/+2": 1, indestructible: 2, vigilance: 1, shadow: 1,
    lore: 3, loyalty: 2, defense: 3, shield: 1, stun: 1, finality: 1, wish: 2, oil: 3, "journey of remembrance": 1,
    "very-long-unknown-label-that-must-wrap-at-phone-width": 1, menace: 0, trample: "2", deathtouch: -1 },
  temp_pt: { p: 2, q: -1 },
};

const faces = [
  { n: "Hanweir Militia Captain", m: "{1}{W}", t: "Creature — Human Soldier" },
  { n: "Westvale Cult Leader", t: "Creature — Human Cleric",
    o: "Westvale Cult Leader's power and toughness are each equal to the number of creatures you control." },
];

const battlefieldCards = [
  { ...card, k: ["Flying", "Shroud", "Scry", "Earthbend", "10,000 Needles", "flying"] },
  { id: "A2", n: "Fleet Captain Christopher Pike", p: 0, q: 6, k: ["Yes", "No"] },
  { id: "A3", n: "Jumbo Cactuar", p: 1, q: 7, k: ["10,000 Needles"] },
  { id: "A4", n: "Badgermole Cub", p: 2, q: 2, k: ["Earthbend"] },
  { id: "A5", n: "Viscera Seer", p: 1, q: 1, k: ["Scry"] },
  { id: "A6", n: "Public keywords", p: 2, q: 2, k: ["Toxic 2", "Protection from red", "Undying"] },
];

export function mountCardConditionSurface(mode: "commander" | "physical" | "ordered" | "held" | "masked" | "stickered" | "designations" | "doors" | "foretold" | "viewer" | "hover" | "face-down" | "printing" | "loyalty" | "emblem" | "battlefield" | "flip") {
  const value = mode === "masked" ? {
    id: "D2", n: "?", fd: 1, fd_method: "disguise", fd_attacked_last_turn: true,
    fd_base: { power: 2, toughness: 2, abilities: ["Ward {2}"] },
    chosen_number: 8, chosen_faction: "Dragons", printed_markers: [{ kind: "ability", abilities: ["Hidden marker"] }],
  } : mode === "stickered" ? {
    ...card, saddle_payments_this_turn: 2, stickers: [{ sticker: "slot" }],
    printed_markers: [{ kind: "ability", abilities: ["Flying"] }],
  } : mode === "designations" ? { ...card, paired_with: "D7", chosen_number: 8, monstrous: 0,
    goad: ["B", "D"], regen: 2, suspected: true, saddled: true, harnessed: true, renowned: true,
    prepared: true, unearthed: true, chosen_faction: "Khans" } : mode === "doors" ? {
      id: "R1", n: "Study", room_doors: { unlocked: ["Study"], locked: ["Cellar"] }, solved: true,
      class_level: 2, monstrous: -1, chosen_number: "8", chosen_faction: "Unknown", regen: 0, suspected: false,
    } : mode === "foretold" ? {
      id: "F1", n: "?", cid: card.cid, fd: 1, foretold: true, foretell_cost: "{1}{U}",
    } : mode === "face-down" ? { id: "A1", cid: card.cid, n: "?", fd: true, p: 2, q: 2,
    ctr: { vigilance: 1 } } : mode === "printing"
      ? { ...card, printing: { set_code: "soi", collector_number: "21", language: "en", finish: "foil" } }
      : mode === "emblem" ? { id: "E1", n: "Emblem", kind: "emblem" } : mode === "loyalty" ? {
        id: "A2", n: "Test planeswalker", t: "Legendary Planeswalker",
        o: "+1: Untap target land. / 0: Add {U}. / −7: Create an emblem.",
      } : card;
  const view = { definitions: { "2d8eba16": { faces } }, events: mode === "emblem" ? [
    { c: "emblem.create", pub: false, d: { object: "E1", abilities: ["Hidden event text."] } },
    { c: "emblem.create", pub: true, d: { object: "E1", abilities: ["Untap your permanents.", "Draw a card."] } },
  ] : [] } as unknown as ProjectedView;
  const upright: ArtworkFace = { index: 0, count: 2, name: "Copper lookout", type_line: "Creature",
    mana_cost: "{1}", oracle_text: "Fixture upright text.", colors: [], power: "2", toughness: "1", loyalty: null, defense: null };
  const reverse = { ...upright, index: 1, name: "Indigo lookout", mana_cost: "", oracle_text: "Fixture inverted text." };
  const flipPrint = { ...upright, layout_name: "Flip card", related_faces: [reverse], shared_print: true };
  const node = document.createElement("div");
  document.body.appendChild(node);
  document.getElementById("root")?.setAttribute("hidden", "");
  const flipped = [{ id: "F1", cid: card.cid, n: "Fixture flipped upright", face: 1, flip: 1 },
    { id: "F2", cid: card.cid, n: "Fixture flipped and tapped", face: 1, flip: 1, tap: 1 }];
  if (mode === "commander") {
    const current = { ...card, cmd: 1, cmd_id: "commander:A:1" };
    const projection = { ...view, state: { players: {
      A: { bf: [current] },
      B: { cmd_dmg: [{ cid: current.cmd_id, n: card.n, owner: "A", amount: 5 },
        { cid: "commander:D:1", n: card.n, owner: "D", amount: 8 }] },
      D: { cmd_dmg: [{ cid: card.cid, n: card.n, amount: 9 }] },
    } } };
    createRoot(node).render(<main><CardInspector value={current} view={projection} expanded /></main>);
    return;
  }
  if (mode === "physical") {
    const print = { printed_sides: [
      { name: "Paper front", mana_cost: "{2}{U}", type_line: "Creature", power: "2", toughness: "3", internal: "Never print" },
      { name: "Paper reverse", type_line: "Planeswalker", oracle_text: "Draw a card.", loyalty: "4" },
    ] };
    const merged = { id: "A15", cid: "de5834ab", fd: 1, n: "Manifest", fd_entry_order: 70,
      component_printed_sides: [{}, print, { printed_side_indices: [0, 1] }] };
    const root = createRoot(node);
    function display(scenario: string) {
      const card = scenario === "Concealed" ? { ...merged, n: "?" } :
        scenario === "Single" ? { id: "A12", cid: merged.cid, n: "Manifest", fd: 1, ...print } :
        scenario === "Switchable" ? { id: "A19", cid: "2d8eba16", n: "Open", ...print } : merged;
      const bf = scenario === "Moved" ? [] : scenario === "Reentered" ? [{ ...merged, fd_entry_order: 71 }] :
        scenario === "Revoked" ? [{ ...merged, component_printed_sides: [] }] : [card];
      const projection = { ...view, state: { players: { A: { bf } }, stack: scenario === "Moved" ? [card] : [] } };
      root.render(<main>
        {["Merged", "Concealed", "Moved", "Reentered", "Revoked", "Single", "Switchable"].map(label =>
          <button key={label} onClick={() => display(label)}>{label}</button>)}
        <CardInspector value={card} view={projection} expanded />
      </main>);
    }
    display("Merged");
    return;
  }
  if (mode === "ordered" || mode === "held") {
    const mask = { fd: 1, n: "?" };
    const hidden = { ...mask, id: "F9", foretold: true, foretell_order: 9078 };
    const visible = { ...mask, id: "F8", foretold: true, foretell_order: 9013, n: "Known to owner" };
    const entry = { ...mask, id: "A7", fd_entry_order: 4823 };
    const cast = { ...mask, id: "S1", fd_cast_order: 7261 };
    const stale = { ...entry, fd_entry_order: 4077 };
    const stillHeld = { ...mask, held_during: "cast", reveal_deferred: true, owner_visible_slot: true, characteristics: {} };
    const privateHold = { ...mask, held_during: "activate", reveal_deferred: false, owner_visible_slot: false, characteristics: {} };
    const rows = mode === "ordered" ? [hidden, visible, entry, cast, stale] : [stillHeld, privateHold];
    const additional = Array.from({ length: 200 }, (_, i) => ({
      ...mask, id: "C" + i, fd_entry_order: 7900 - i,
    }));
    const projection = { ...view, state: {
      players: { A: { bf: [entry], ex: [hidden, visible] }, B: { bf: [
        { ...mask, id: "B7", fd_entry_order: 4078 }, { ...mask, id: "B8", fd_entry_order: 5027 }, ...additional,
      ] } },
      stack: [{ ...mask, id: "S2", fd_cast_order: 7334 }, cast],
    } };
    createRoot(node).render(<main>{rows.map((row, i) => <div key={i}>
      <CardTile value={row} view={projection} onInspect={() => undefined} />
      <CardInspector value={row} view={projection} expanded />
    </div>)}</main>);
    return;
  }
  createRoot(node).render(<main className="game-shell">
    {mode === "battlefield" || mode === "flip" ? <div className="battlefield-row" style={{ width: 720, height: 210 }}>
      {(mode === "flip" ? flipped : battlefieldCards).map((value) => <div className="battlefield-card-slot" key={value.id}>
        <CardTile value={value} view={view} table="battlefield" onInspect={() => undefined} />
      </div>)}
    </div> : <div className="card-preview-dialog">
      <CardInspector value={value} view={view} expanded={mode !== "hover"} previewOnly={mode === "hover"} />
    </div>}
    {mode === "flip" && <div style={{ width: 220 }}>
      <ArtworkCardFace face={flipPrint} src="data:image/svg+xml,%3Csvg%20xmlns='http://www.w3.org/2000/svg'%20width='63'%20height='88'/%3E" />
    </div>}
  </main>);
}
