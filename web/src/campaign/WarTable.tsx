import { lazy, Suspense, useCallback, useState } from "react";
import { townSites, type CampaignTown, type WarTableProps } from "./presentation";
import { SceneBoundary, useReducedMotion } from "./scene/SceneSupport";
import { CardInspect } from "./CardInspect";
import { Icon } from "./CampaignIcons";
import "./WarTable.css";

export type { WarTableProps, CampaignTown } from "./presentation";
const Atlas = lazy(() => import("./scene/Atlas"));

const sigils = {
  crossroads: "M3 20V9h4v4h10V9h4v11h-4a5 5 0 0 0-10 0zM5 9V4m14 5V4M2 5h6m8 0h6",
  archive: "M12 20V7Q8 3 2 5v13q6-2 10 2 4-4 10-2V5Q16 3 12 7M5 9l4 1m6 0 4-1",
  foundry: "M3 20V10l5 3V9l6 4 1-10h4l1 17zM7 17h1m3 0h1m3 0h1",
  sanctuary: "M12 21C1 21 2 10 2 10q7 0 10 8 3-8 10-8s1 11-10 11Zm0-3Q5 10 12 2q7 8 0 16Z",
};

function stateOf(town: CampaignTown) {
  if (town.front) return town.occupied ? "Liberate" : "Defend";
  if (town.expedition) return "Expedition";
  if (town.liberated) return "Liberated";
  return town.occupied ? "Occupied" : town.protected ? "Protected" : "Friendly";
}

function Landmark({ town }: { town: CampaignTown }) {
  return <>
    <span className="ember-town-model" aria-hidden="true">
      <svg viewBox="0 0 24 24"><path d={sigils[town.role]} /></svg>
    </span>
    <span className="ember-town-ribbon">
      <span>{town.name}</span>
      <small>{town.front && <Icon name={town.occupied ? "swords" : "shield"} size={12} />}
        {stateOf(town)}</small>
    </span>
  </>;
}

export function WarTable(props: WarTableProps) {
  const { className, towns, selectedId, onSelect, commander, boss, finale, completed } = props;
  const { onLandmark, raid } = props;
  const reduced = useReducedMotion();
  const [inspect, setInspect] = useState<"commander" | "boss">();
  const preview = inspect === "commander" ? commander : inspect === "boss" ? boss : undefined;
  const [graphics, setGraphics] = useState<"loading" | "ready" | "flat">("loading");
  const ready = useCallback(() => setGraphics(current => current === "flat" ? current : "ready"), []);
  const fallback = useCallback(() => setGraphics("flat"), []);
  return <section className={["ember-atlas", className].filter(Boolean).join(" ")} aria-label="The Ember March"
    data-frontier-map="" data-renderer={graphics} data-finale={finale || undefined} data-completed={completed || undefined}>
    <div className="ember-chart">
      {graphics !== "flat" && <SceneBoundary onUnavailable={fallback}>
        <Suspense fallback={null}>
          <Atlas {...props} reduced={reduced} onReady={ready} onUnavailable={fallback} />
        </Suspense>
      </SceneBoundary>}
      {commander ? <button type="button" className="ember-refuge" title={commander.name}
        aria-pressed={onLandmark ? selectedId === "refuge" : undefined}
        aria-label={onLandmark ? "Emberwatch, safe refuge" : "Inspect your commander, " + commander.name}
        onClick={() => onLandmark ? onLandmark("refuge") : setInspect("commander")}>
        <strong>Emberwatch</strong>
        <span>{onLandmark ? "Refuge" : commander.name}</span>
      </button> : <span className="ember-refuge">Emberwatch</span>}
      {boss ? <button type="button" className="ember-bastion" title={boss.name}
        aria-pressed={onLandmark ? selectedId === "boss" : undefined}
        aria-label={(onLandmark ? "Scout stronghold, " : "Inspect boss commander, ") + boss.name}
        onClick={() => onLandmark ? onLandmark("boss") : setInspect("boss")}>
        <strong>{boss.name.split(",")[0]}</strong>
        <span>{completed ? "Secured" : finale ? "Final assault" : "Stronghold"}</span>
      </button> : <span className="ember-bastion">Stronghold</span>}
      {raid && onLandmark && <button type="button" className="ember-caravan"
        aria-label="Supply caravan" aria-pressed={selectedId === "raid"} onClick={() => onLandmark("raid")}>
        <span>Caravan</span>
      </button>}
      {towns.map(town => {
        const site = townSites[town.role];
        const selected = town.id === selectedId;
        const details = {
          className: "ember-town", "data-town": town.id, "data-front": town.front || undefined,
          "data-occupied": town.occupied || undefined, "data-selected": selected || undefined,
          "data-protected": town.protected || undefined, "data-liberated": town.liberated || undefined,
          "data-risk": town.atRisk || undefined, "data-expedition": town.expedition || undefined,
          style: { left: site.x * 100 + "%", top: site.y * 100 + "%" },
        };
        return onSelect
          ? <button key={town.id} type="button" {...details} aria-pressed={selected}
              onClick={() => onSelect(town.id)}><Landmark town={town} /></button>
          : <span key={town.id} {...details}><Landmark town={town} /></span>;
      })}
    </div>
    {preview && <CardInspect cards={[preview]} index={0} onClose={() => setInspect(undefined)} />}
  </section>;
}
