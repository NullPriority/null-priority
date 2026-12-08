import { createRoot } from "react-dom/client";
import { ArtworkCardFace, type ArtworkFace } from "../../src/ArtworkCardFace";
import { CardInspector, CardTile } from "../../src/CardSurface";
import type { JsonValue } from "../../src/generated/protocol";
import type { ProjectedView } from "../../src/protocol";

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

export function mountCardConditionSurface(mode: "viewer" | "hover" | "face-down" | "printing" | "loyalty" | "emblem" | "battlefield" | "flip") {
  const value = mode === "face-down" ? { id: "A1", cid: card.cid, n: "?", fd: true, p: 2, q: 2,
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
