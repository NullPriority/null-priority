import { createRoot } from "react-dom/client";
import { CardInspector } from "../../src/CardSurface";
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

export function mountCardConditionSurface(mode: "viewer" | "hover" | "face-down" | "printing" | "loyalty" | "emblem") {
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
  const node = document.createElement("div");
  document.body.appendChild(node);
  document.getElementById("root")?.setAttribute("hidden", "");
  createRoot(node).render(<main className="game-shell">
    <div className="card-preview-dialog">
      <CardInspector value={value} view={view} expanded={mode !== "hover"} previewOnly={mode === "hover"} />
    </div>
  </main>);
}
