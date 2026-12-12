import { useContext, useEffect, useMemo, useRef, useState } from "react";
import { list, record } from "../../choices";
import type { JsonValue } from "../../generated/protocol";
import type { ProjectedView } from "../../protocol";
import { projectedKeywords } from "../../tablePresentation";
import { InspectionContext } from "./InspectionProvider";
import { visibleCardRules } from "./visibleCardRules";

function visibleFields(card: Record<string, JsonValue>, definition: Record<string, JsonValue> | undefined) {
  const face = record(list(definition?.faces)[Number(card.face ?? 0)]);
  const { oracle, display } = visibleCardRules(card, definition);
  const abilities = projectedKeywords(display.keywords ?? card.k ?? face.k ?? definition?.k);
  return {
    "face": [card.face ?? 0, card.n],
    "type and cost": [card.t ?? face.t ?? definition?.t, card.m ?? face.m ?? definition?.m],
    "power and toughness": [String(card.p ?? definition?.p ?? ""), String(card.q ?? definition?.q ?? ""), display.stats],
    "abilities": [...new Set(abilities.map(ability => ability.toLowerCase()))].sort(),
    "rules text": [display.text_mode ?? "printed", display.text ?? oracle],
    "counters": Object.entries(record(card.ctr)).sort(([left], [right]) => left.localeCompare(right)),
    "status": [Boolean(card.tap), Number(card.dmg ?? 0), Boolean(card.phased_out), card.ctl, card.owner, card.at],
  };
}

type Update = { key: string; text: string; announce: boolean; sequence: number };
const labels = new Intl.ListFormat("en", { style: "long", type: "conjunction" });

export function LiveInspectionUpdate({ value, view }: { value: JsonValue | null; view: ProjectedView }) {
  const channel = useContext(InspectionContext);
  const marker = useRef<HTMLSpanElement>(null);
  const row = useMemo(() => record(value), [value]);
  const { id, cid } = row;
  const definition = typeof cid === "string" ? view.definitions[cid] : undefined;
  // The viewer passes only a live battlefield row. Clear a lost face before exposing any update.
  const key = typeof id === "string" && row.n && row.n !== "?" && !row.fd
    ? JSON.stringify([record(view.state.game).id, view.principal, view.timeline, id, cid]) : "";
  const fields = useMemo(() => key ? visibleFields(row, definition) : null, [key, row, definition]);
  const previous = useRef<{ key: string; fields: typeof fields }>(undefined);
  const sequence = useRef(0);
  const [update, setUpdate] = useState<Update>();

  useEffect(() => {
    const before = previous.current;
    previous.current = { key, fields };
    const old = before?.fields;
    if (!fields || !old || before?.key !== key) {
      setUpdate(undefined);
      return;
    }
    const changed = (Object.keys(fields) as (keyof typeof fields)[])
      .filter(field => JSON.stringify(fields[field]) !== JSON.stringify(old[field]));
    if (!changed.length) return;
    const viewer = marker.current?.closest("[data-meridian-viewer]");
    const withinViewer = viewer?.contains(viewer.ownerDocument.activeElement);
    const announce = Boolean(withinViewer || typeof id === "string" && channel?.shouldAnnounceUpdate(id));
    setUpdate({ key, text: labels.format(changed), announce, sequence: ++sequence.current });
  }, [channel, fields, id, key]);

  const current = update?.key === key ? update : undefined;
  return <>
    <span className="table-viewer-update" hidden={!current} aria-hidden="true">
      {current && <>Updated {current.text}</>}
    </span>
    <span ref={marker} className="table-viewer-update-announcement" role="status" aria-label="Card updates">
      {current?.announce && <span key={current.sequence}>Updated {current.text}.</span>}
    </span>
  </>;
}
