import { useState } from "react";
import { createRoot } from "react-dom/client";
import { PlayerBoard, attachedBattlefieldCards } from "../../src/PlayerBoard.tsx";
import type { ProjectedView } from "../../src/protocol.ts";
import type { JsonValue } from "../../src/generated/protocol.ts";
import { RecentActivity } from "../../src/RecentActivity.tsx";
import { projectedPublicEvents, TableMotion } from "../../src/TableMotion.tsx";
import { publicEventSummary } from "../../src/tablePresentation.ts";

const goblin = { id: "B19", cid: "30997b43", n: "Raging Goblin", t: "Creature", p: 1, q: 1 };
const cards = new Map<string, JsonValue>([[goblin.id, goblin]]);
const events = [
  { id: 8, c: "turn.begin", a: "C", s: "Turn 6 began for C.", pub: true },
  { id: 9, c: "card.draw", a: "C", s: "C drew 1 card(s).", pub: true },
  { id: 10, c: "turn.begin", a: "B", s: "Turn 7 began for B (extra).", pub: true },
  { id: 11, c: "mana.produce", a: "B", s: "B tapped B1 for {'R': 2}.", pub: true },
  { id: 12, c: "combat.block", a: "B", s: "B declared 1 blocker(s).", pub: true },
  { id: 13, c: "zone.move", a: "B", s: "Raging Goblin moved from the battlefield to the graveyard.", cards: [goblin], pub: true },
  { id: 14, c: "zone.move", a: "B", s: "PRIVATE-ZONE-MARKER", pub: false },
];

function Surface() {
  const [done, setDone] = useState(false);
  const [fullScreen, setFullScreen] = useState(false);
  const players = { A: { in: 1, life: 35, turns_begun: 2, bf: [goblin] },
    B: { in: done ? 0 : 1, life: done ? 0 : 1, turns_begun: 3, bf: [] } };
  const view = {
    principal: "pilot:A",
    definitions: {},
    state: { players },
    events: done ? [...events,
      { id: 15, c: "player.eliminated", a: "B", s: "Lost the game after reaching 0 life.", pub: true },
      { id: 16, c: "card.draw", a: "C", s: "C drew 1 card(s).", pub: true },
    ] : events,
  } as unknown as ProjectedView;
  return <main className="game-shell">
    <TableMotion view={view} ownSeat="A" />
    <section className="table-workspace main-table-workspace">
      <section className="boards-grid one-opponent">
        {Object.entries(players).filter(([, player]) => player.in).map(([seat, player]) => <PlayerBoard
          key={seat} seat={seat} player={player} active={seat === "B"} priority={false} mine={seat === "A"}
          view={view} labelFor={(ref) => ref} cardActions={[]} attachments={attachedBattlefieldCards(players)}
          onInspectCard={() => undefined} highlightedTargets={[]} selectedCardRef="" dropEnabled={false}
          getDraggedCard={() => ""} dragRelease={0} />)}
      </section>
      <aside className="table-sidebar">
        <RecentActivity events={projectedPublicEvents(view)} cards={cards} describeEvent={publicEventSummary}
          seatTurns={players} latestTurn={7} onInspect={() => undefined} onOpenLog={() => undefined}
          collapsed={false} onToggle={() => undefined} showPanel
          fullScreen={fullScreen} onFullScreenChange={setFullScreen} dialogHost={null} />
      </aside>
    </section>
    <div className="table-bottom-dock"><button onClick={() => setDone(true)}>Apply public outcome</button></div>
  </main>;
}

export function mountRecordedActivitySurface() {
  const node = document.createElement("div");
  document.body.append(node);
  document.getElementById("root")?.setAttribute("hidden", "");
  createRoot(node).render(<Surface />);
}
