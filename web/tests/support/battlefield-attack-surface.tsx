import { createRoot } from "react-dom/client";
import { useState } from "react";
import { BattlefieldAttackControls, useBattlefieldAttacks } from "../../src/BattlefieldAttacks.tsx";
import { attachedBattlefieldCards, PlayerBoard } from "../../src/PlayerBoard.tsx";
import type { JsonValue, LegalAction } from "../../src/generated/protocol.ts";
import type { ProjectedView } from "../../src/protocol.ts";

const players: Record<string, Record<string, JsonValue>> = {
  A: { life: 36, bf: [
    { id: "A1", cid: "09ff28b1", n: "Gravecrawler", t: "Creature", p: 3, q: 2, ctr: { "+1/+1": 1 } },
    { id: "A2", cid: "0c23fefe", n: "Bloom Tender", t: "Creature", p: 1, q: 1 },
    { id: "A3", cid: "47a785ed", n: "Spellseeker", t: "Creature", p: 1, q: 1, tap: true },
    { id: "A4", cid: "ca204b66", n: "Lightning Greaves", t: "Artifact — Equipment", at: "A1" },
  ] },
  B: { life: 40, bf: [
    { id: "B1", cid: "52241b9c", n: "Sai, Master Thopterist", t: "Creature", p: 1, q: 4 },
    { id: "B2", cid: "a20dd48d", n: "Karn, the Great Creator", t: "Planeswalker", lc: 5 },
  ] },
  C: { life: 24, bf: [{ id: "C1", cid: "55eca80c", n: "Ophiomancer", t: "Creature", p: 2, q: 2 }] },
};
const displayLabels = new Map(Object.entries(players).flatMap(([seat, player]) =>
  [[seat, `Seat ${seat}`] as const, ...(player.bf as { id: string; n: string }[]).map((card) => [card.id, card.n] as const)]));
const attacks = { name: "attackers", control: "assignment_map", required: true, allow_none: true, rows: [
  { value: "A1", options: [{ value: "B" }, { value: "C" }] },
  { value: "A2", options: [{ value: "C" }, { value: "B2" }] },
] };
const cost = { name: "phyrexian_payments", control: "assignment_map", allow_none: true, rows: [{
  value: "tax-A1-C", label: "Attack tax", options: [{ value: "mana", label: "Pay {W}" }, { value: "life", label: "Pay 2 life" }],
}] };
const declarationCosts = [{ id: "tax-A1-C", variable: "A1", option: "C", kind: "phyrexian" }];
const detached = new Set(["C"]);
const labelFor = (ref: string) => displayLabels.get(ref) ?? ref;

type FixtureOptions = { spectator: boolean; taxed: boolean; compact: boolean; allowEmpty?: boolean; sole?: boolean | "mixed" };

function Surface({ spectator, taxed, compact, allowEmpty, sole }: FixtureOptions) {
  const [offer, setOffer] = useState(1);
  const [actor, setActor] = useState("A");
  const attackers = sole ? { ...attacks, rows: [
    { value: "A1", options: [{ value: "C" }] },
    sole === "mixed" ? attacks.rows[1] : { value: "A2", options: [{ value: "B2" }] },
  ] } : attacks;
  const action: LegalAction = {
    id: "attack", action: "attack", form: { v: 1, submit_label: "Confirm attackers", fields: taxed ? [attackers, cost] : [attackers] },
  };
  const view = {
    principal: spectator ? "spectator" : "pilot:A", definitions: {},
    state: { game: { id: "fixture" }, players },
    decision: { id: String(offer), kind: "combat.attackers", actor, legal_actions: [action],
      ctx: { ...(taxed ? { declaration_costs: declarationCosts } : {}),
        ...(allowEmpty !== undefined ? { allows_empty_attack: allowEmpty } : {}) } },
  } as unknown as ProjectedView;
  const attack = useBattlefieldAttacks(view, true, (action, choices) => {
    document.body.dataset.attackCommands = JSON.stringify([action.id, choices]);
    return true;
  });
  const attachments = attachedBattlefieldCards(players);
  return <main className="game-shell">
    <section className="table-workspace main-table-workspace">
      <section className={`boards-grid one-opponent${compact ? " compact-board-row" : ""}`}>
        {["B", "C", "A"].map((seat) => <PlayerBoard
          key={seat} seat={seat} player={players[seat]} active={seat === "A"} priority={false}
          mine={seat === "A"} hidden={seat === "C" || compact && seat !== "A"}
          view={view} labelFor={labelFor} cardActions={[]} attachments={attachments}
          attack={attack} onInspectCard={() => undefined} highlightedTargets={[]}
          selectedCardRef="" dropEnabled={false} getDraggedCard={() => ""} dragRelease={0} />)}
      </section>
    </section>
    <div className="table-bottom-dock">
      {attack && <section id="decision-tray" className="decision-panel">
        <BattlefieldAttackControls attack={attack} view={view} labelFor={labelFor} detached={detached} />
      </section>}
    </div>
    <button className="link-button" type="button" onClick={() => setOffer((previous) => previous + 1)}>Renew attack decision</button>
    {sole && <button type="button" onClick={() => setActor("B")}>Change attacking player</button>}
  </main>;
}

export function mountBattlefieldAttackSurface(options: FixtureOptions) {
  const node = document.createElement("div");
  document.body.appendChild(node);
  document.getElementById("root")?.setAttribute("hidden", "");
  createRoot(node).render(<Surface {...options} />);
}
