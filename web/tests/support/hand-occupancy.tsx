import { useState, type CSSProperties } from "react";
import { createRoot } from "react-dom/client";
import { HandRail } from "../../src/HandRail.tsx";
import type { ProjectedView } from "../../src/protocol.ts";
import { useTableDockClearance } from "../../src/useTableDockClearance.ts";

const view: ProjectedView = {
  principal: "pilot:A", viewHash: "hand-layout-fixture", viewRevision: 1, packetNumber: 1,
  state: { players: { A: {}, B: {} } }, definitions: {}, events: [],
};

function Layout() {
  const [dockRef, clearance] = useTableDockClearance();
  const [handCount, setHandCount] = useState(3);
  const [rail, setRail] = useState(true);
  const [outside, setOutside] = useState(false);
  const cards = Array.from({ length: handCount }, (_, index) => ({ id: `A${index + 1}`, n: `Hand card ${index + 1}` }));

  return <main className="game-shell" style={{ ...clearance, "--hand-share": "66%", "--hand-panel-height": "260px" } as CSSProperties}>
    <header className="game-topbar" aria-label="Table header">Main Phase 1</header>
    <div className={`table-workspace main-table-workspace${rail ? " has-stack-rail" : ""}`}>
      <div className="board-view-bar">
        <button type="button" onClick={() => setHandCount(3)}>Short hand</button>
        <button type="button" onClick={() => setHandCount(18)}>Full hand</button>
        <button type="button" onClick={() => setRail(!rail)}>{rail ? "Hide rail" : "Show rail"}</button>
        <button type="button" onClick={() => setOutside(!outside)}>Toggle out-of-flow form</button>
      </div>
      <section className="boards-grid" aria-label="Commander battlefield" />
      {rail && <aside className="table-sidebar" aria-label="Table rail">
        <section className="stack-panel"><button type="button" onClick={() => {
          window.open("about:blank", "layout-viewer", "popup,width=360,height=540");
          setRail(false);
        }}>Pop out viewer</button></section>
      </aside>}
    </div>
    <div ref={dockRef} className="table-bottom-dock" data-testid="table-bottom-dock">
      <div className="hand-and-zones">
        <section className="hand-panel" data-testid="hand-panel">
          <header><h2>Your hand</h2><div className="hand-panel-controls">{handCount} cards</div></header>
          <HandRail cards={cards} zoneOffers={new Map()} view={view} artFocused={false} selection={null}
            selectedRef="" actionsForCard={() => []} onIntent={() => undefined} onInspect={() => undefined}
            onDrag={() => undefined} onDrop={() => undefined} />
        </section>
      </div>
      <div className="table-dock-toolbar">
        <div className="turn-yield-dock" data-testid="turn-yield-dock">
          <details className="loop-controls"><summary>Loop shortcut</summary><p>Repeat an exact action</p></details>
          <details className="priority-controls"><summary>Priority stops</summary><p>Set stops</p></details>
          <button type="button" className="table-control-toggle">Pass turn</button>
        </div>
        <div className="local-zone-dock"><div className="zone-piles">
          <button type="button" className="zone-pile">Exile 0</button>
          <button type="button" className="zone-pile">Library 91</button>
          <button type="button" className="zone-pile">Graveyard 0</button>
        </div></div>
      </div>
      <div className="decision-dock" data-testid="decision-dock">
        <div className="adaptive-decision-surface">
          {!outside && <section className="decision-panel" data-testid="decision-panel">
            <form className="public-action-draft" onSubmit={(event) => {
              event.preventDefault();
              document.body.dataset.confirmed = "true";
            }}>
              <header><h2>Choose a target</h2></header>
              <label>Target<select defaultValue="Seat B"><option>Seat B</option></select></label>
              <footer><button type="submit">Confirm choice</button></footer>
            </form>
          </section>}
        </div>
      </div>
    </div>
  </main>;
}

export function mountHandOccupancy() {
  const node = document.createElement("div");
  document.body.appendChild(node);
  document.getElementById("root")?.setAttribute("hidden", "");
  createRoot(node).render(<Layout />);
}
