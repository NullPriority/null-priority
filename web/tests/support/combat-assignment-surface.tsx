import { createRoot } from "react-dom/client";
import { ContextualDecision } from "../../src/ContextualDecision.tsx";
import { AdaptiveDecisionSurface } from "../../src/AdaptiveDecisionSurface.tsx";
import type { LegalAction } from "../../src/generated/protocol.ts";
import type { ProjectedView } from "../../src/protocol.ts";

const creatureFaces = [
  ["09ff28b1", "Gravecrawler", 2, 1], ["0c23fefe", "Bloom Tender", 2, 2],
  ["0c7ba712", "Padeem, Consul of Innovation", 1, 4], ["0fdfe986", "Arcum Dagsson", 2, 2],
  ["10180e2f", "Protean Hulk", 6, 6], ["180e1a7e", "Reckless Fireweaver", 1, 3],
  ["20347559", "Elves of Deep Shadow", 1, 1], ["22f1a4a4", "Deathrite Shaman", 1, 2],
  ["34994475", "Mole Man, Moloid Master", 3, 4], ["3640c29b", "Roaming Throne", 4, 4],
  ["4507df69", "Wight of the Reliquary", 4, 5], ["463865bc", "Seedborn Muse", 2, 4],
  ["47a785ed", "Spellseeker", 1, 1], ["52241b9c", "Sai, Master Thopterist", 1, 4],
  ["55eca80c", "Ophiomancer", 2, 2], ["5bc66b18", "Zimone and Dina", 3, 4],
  ["726d9d2c", "Marionette Apprentice", 1, 2], ["76b003e0", "Zulaport Cutthroat", 1, 1],
  ["8a3ad2ef", "Springheart Nantuko", 1, 1], ["9070c98b", "Stridehangar Automaton", 3, 4],
  ["94f01534", "Elvish Reclaimer", 3, 4], ["9fc28e1f", "Goblin Welder", 1, 1],
  ["a7ac5d98", "Brudiclad, Telchor Engineer", 4, 4], ["a8c047fc", "Shuri, Wakandan Inventor", 2, 4],
] as const;

export function mountCombatAssignmentSurface(sourceCount = 16, blocking = true) {
  const battlefield = (count: number, seat: string, offset: number) =>
    Array.from({ length: count }, (_, index) => {
      const [cid, n, p, q] = creatureFaces[(offset + index) % creatureFaces.length];
      return { cid, n, p, q, id: seat + (index + 1), ctl: seat, t: "Creature" };
    });
  const sources = battlefield(sourceCount, "A", 0);
  const incoming = battlefield(8, "B", 16);
  const targets = blocking ? incoming.map(({ id }) => id) : ["B", "C", "D"];
  const name = blocking ? "blocks" : "attackers";
  const action: LegalAction = {
    id: "combat", action: "combat",
    form: { v: 1, fields: [{
      name, control: "assignment_map",
      rows: sources.map(({ id }, index) => ({
        value: id, maximum: !blocking || index !== 1 ? 1 : 2,
        options: targets.filter((_, targetIndex) => index !== 2 || targetIndex === 0).map((value) => ({ value })),
      })),
      ...(blocking ? { minimum_group_sizes: { B2: 2 } } : {}),
    }] },
  };
  const view = {
    principal: "pilot:A", definitions: {},
    state: { players: { A: { bf: sources, life: 39 }, B: { bf: incoming, life: 36 }, C: { life: 24 }, D: { life: 40 } } },
    decision: {
      kind: blocking ? "combat.blockers" : "combat.attackers",
      actor: "A", id: "decision", legal_actions: [action],
      ctx: blocking ? { attackers: incoming.map(({ id }) => id) } : {},
    },
  } as unknown as ProjectedView;

  const node = document.createElement("div");
  document.body.appendChild(node);
  document.getElementById("root")?.setAttribute("hidden", "");
  createRoot(node).render(<main className="game-shell combat-test-surface">
    <AdaptiveDecisionSurface decisionKey="combat-test" mode="choice" label="Combat assignments">
      {(presentation) => <section className="decision-panel">
        <ContextualDecision action={action} view={view} disabled={false} submitting={false} autoPass={false}
          labelFor={(ref) => ref} presentation={presentation}
          onSubmit={(_action, choices) => { document.body.dataset.combatChoices = JSON.stringify(choices[name]); }} />
      </section>}
    </AdaptiveDecisionSurface>
  </main>);
}
