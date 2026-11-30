import { createRoot } from "react-dom/client";
import { ContextualDecision } from "../../src/ContextualDecision";
import type { ChoiceForm, Decision, LegalAction } from "../../src/generated/protocol";
import type { ProjectedView } from "../../src/protocol";

export function mountLibraryLook(operation: "scry" | "surveil", count: 1 | 3, authorized: boolean) {
  const alternate = operation === "scry" ? "bottom" : "graveyard";
  const cards = [
    { id: "A901", n: "Private Island" },
    { id: "A902", n: "Private Forest" },
    { id: "A903", n: "Private Swamp" },
  ].slice(0, count);
  const form: ChoiceForm = { v: 1, submit_label: "Confirm selection", fields: [{
    name: "cards", control: "ordered_partition", required: true, label: "Cards",
    options: cards.map(({ id, n }) => ({ value: id, label: n })),
    partitions: {
      top: { label: "Top of library", order: "top_to_bottom" },
      [alternate]: { label: operation === "scry" ? "Bottom of library" : "Graveyard",
        order: operation === "scry" ? "bottom_to_top" : "graveyard_top_to_bottom" },
    },
  }] };
  const action: LegalAction = { id: "choose", action: "choose", form };
  const decision: Decision = {
    id: "library-choice", kind: "semantic.choice", actor: "A", cap: "fixture-authority", allow: ["choose"],
    legal_actions: [action], ctx: { operation },
  };
  const view: ProjectedView = {
    principal: authorized ? "pilot:A" : "pilot:B", decision: authorized ? decision : undefined,
    viewHash: "fixture-hash", viewRevision: 1, packetNumber: 1, events: [], definitions: {},
    state: { players: { A: authorized ? { known_top: cards } : { library_count: 3 }, B: {} } },
  };
  const node = document.createElement("div");
  document.body.appendChild(node);
  document.getElementById("root")?.setAttribute("hidden", "");
  createRoot(node).render(<main className="game-shell">
    {view.decision && <ContextualDecision action={action} view={view} disabled={false} submitting={false}
      labelFor={(id) => cards.find((card) => card.id === id)?.n ?? "Card"}
      onInspect={() => undefined}
      onSubmit={(submitted, choices) => { document.body.dataset.answer = JSON.stringify({ action: submitted.id, choices }); }} />}
  </main>);
}
