import { useState } from "react";
import { createRoot } from "react-dom/client";
import { TableFacts } from "../../src/TableFacts.tsx";
import { SessionOutcomes } from "../../src/SessionOutcomes.tsx";
import { usePublicEventHistory } from "../../src/usePublicEventHistory.ts";
import type { ProjectedView } from "../../src/protocol.ts";

function Session() {
  const [expanded, setExpanded] = useState(false);
  const [timeline, setTimeline] = useState("initial");
  const history = usePublicEventHistory("sample", true, timeline, "spectator");
  const view: ProjectedView = { principal: "spectator", timeline, packetNumber: 1, viewHash: "example",
    viewRevision: 10, decision: null, events: [], definitions: {}, state: {} };
  return <>
    <button disabled={!history.ready} onClick={history.refresh}>Reconnect</button>
    <button onClick={() => { setExpanded(false); setTimeline("replacement"); }}>Replace timeline</button>
    <SessionOutcomes key={timeline} view={view} history={history} expanded={expanded} setExpanded={setExpanded} motion pending={false} />
  </>;
}

export function mount() {
  createRoot(document.body.appendChild(document.createElement("div"))).render(<Session />);
}

export function mountFacts() {
  const view: ProjectedView = {
    principal: "spectator", packetNumber: 1, viewHash: "sample", viewRevision: 1,
    decision: null, events: [], definitions: {},
    state: {
      game: { day_night: "night" },
      combat: { bands: [["A1", "A2", "missing"]] },
      assist_cast: { spell: "Sample spell", caster: "A", helper: "B" },
      players: {
        A: { bf: [{ id: "A1", n: "Guard" }, { id: "A2", n: "Hidden object", fd: 1 }],
          citys_blessing: true, companion: { n: "Public creature" }, sticker_sheets: { chosen: ["Sample"] },
          exile_piles: [{ face_up_count: 1, face_down_count: 3, group: "Hidden object" }] },
        C: { left: [{ n: "Former commander" }, { n: "Hidden object", fd: 1 }] },
        B: { enduring_story: true, companion: { n: "Hidden object", fd: 1 },
          dungeon_journey: { completed: 2, completed_by_dungeon: { undercity: 2 } } },
      },
    },
  };
  createRoot(document.body.appendChild(document.createElement("div"))).render(<div className="game-status-line">
    <TableFacts view={view} />
  </div>);
}
