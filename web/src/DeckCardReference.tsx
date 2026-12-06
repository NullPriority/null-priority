import { Fragment, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { ApiError, request, type DeckPrinting } from "./api";
import { CardInspector, FloatingTablePreview } from "./CardSurface";
import { catalogCache } from "./catalogCache";
import type { JsonValue } from "./generated/protocol";
import "./deck-card-reference.css";

type CatalogFace = {
  name: string; mana_cost: string; type_line: string; oracle_text: string;
  power: string | null; toughness: string | null;
};
type CatalogCard = { oracle_id: string; face: number; faces: CatalogFace[] };
type ReferencePart = { text: string; name?: string };
const candidates = catalogCache<CatalogCard | null>(256);

export function splitCardReferences(text: string): ReferencePart[] {
  const parts: ReferencePart[] = [];
  let cursor = 0;
  for (const match of text.matchAll(/(?<![\[\\])\[\[([^\[\]\r\n]{1,200})\]\](?!\])/gu)) {
    const name = match[1].trim();
    if (!name || /[\u0000-\u001f\u007f]/u.test(name)) continue;
    if (cursor < match.index) parts.push({ text: text.slice(cursor, match.index) });
    parts.push({ text: match[0], name });
    cursor = match.index + match[0].length;
  }
  if (cursor < text.length) parts.push({ text: text.slice(cursor) });
  return parts;
}

export function CardReferenceText({ text }: { text: string }) {
  return <>{splitCardReferences(text).map((part, index) => part.name
    ? <CardReference key={index} name={part.name} />
    : <Fragment key={index}>{part.text}</Fragment>)}</>;
}

export function CardReferenceList({ names }: { names: readonly string[] }) {
  return <>{names.map((name, index) => <Fragment key={index}>
    {index > 0 ? " · " : ""}<CardReference name={name} />
  </Fragment>)}</>;
}

function inspectorFace(face: CatalogFace) {
  return { n: face.name, m: face.mana_cost, t: face.type_line, o: face.oracle_text, p: face.power, q: face.toughness };
}

function CardReferenceReader({ name, record, problem, printing, preview }: {
  name: string; record?: CatalogCard | null; problem: boolean; printing?: DeckPrinting; preview?: boolean;
}) {
  if (!record) {
    const message = problem ? "The card catalog could not be reached."
      : record === null ? "Card not found in the local catalog." : "Loading card…";
    return <p className="deck-reference-status" role="status">{message}</p>;
  }
  const faces = record.faces.map(inspectorFace);
  const value: JsonValue = { ...faces[record.face], n: faces[record.face]?.n ?? name, cid: record.oracle_id, face: record.face,
    ...(printing ? { printing } : {}) };
  return <CardInspector value={value} view={{ definitions: { [record.oracle_id]: { faces } }, events: [] }}
    expanded={!preview} previewOnly={preview} />;
}

export function CardReference({ name, printing }: { name: string; printing?: DeckPrinting }) {
  const trigger = useRef<HTMLButtonElement>(null);
  const dialog = useRef<HTMLDialogElement>(null);
  const title = useId();
  const [hover, setHover] = useState(false);
  const [focused, setFocused] = useState(false);
  const [open, setOpen] = useState(false);
  const [resolved, setResolved] = useState<{ key: string; record: CatalogCard | null }>();
  const [problem, setProblem] = useState(false);
  const active = hover || focused || open;
  const key = name.normalize("NFKC").toLowerCase();
  const data = resolved?.key === key ? resolved.record : candidates.get(key);

  useEffect(() => {
    if (!active) return;
    let current = true;
    setProblem(false);
    const path = "/api/v1/cards/reference?" + new URLSearchParams({ name });
    void candidates.load(key, () => request<CatalogCard>(path).catch((error: unknown) => {
      if (error instanceof ApiError && error.status === 404) return null;
      throw error;
    })).then((card) => { if (current) setResolved({ key, record: card }); }).catch(() => { if (current) setProblem(true); });
    return () => { current = false; };
  }, [active, key, name]);

  useLayoutEffect(() => {
    if (open && dialog.current && !dialog.current.open) dialog.current.showModal();
  }, [open]);

  const anchor = trigger.current;
  return <>
    <button className="deck-card-reference" ref={trigger} type="button" aria-haspopup="dialog"
      onMouseEnter={() => setHover(true)} onMouseLeave={() => setHover(false)}
      onFocus={() => setFocused(true)} onBlur={() => setFocused(false)}
      onKeyDown={(event) => {
        if (event.key === "Escape" && (hover || focused) && !open) {
          event.stopPropagation();
          setHover(false);
          setFocused(false);
        }
      }} onClick={() => setOpen(true)}>{name}</button>
    {active && !open && anchor && <FloatingTablePreview anchor={anchor} className="deck-card-reference-preview">
      <CardReferenceReader name={name} record={data} problem={problem} printing={printing} preview />
    </FloatingTablePreview>}
    {open && anchor && createPortal(<dialog ref={dialog} className="card-preview-dialog deck-card-reference-dialog"
      aria-labelledby={title} onClose={(event) => {
        event.stopPropagation();
        setOpen(false);
        setHover(false);
        setFocused(false);
      }}>
      <header><h2 id={title}>{name} card details</h2>
        <button type="button" className="secondary-button" autoFocus onClick={() => dialog.current?.close()}>Close</button>
      </header>
      <CardReferenceReader name={name} record={data} problem={problem} printing={printing} />
    </dialog>, anchor.ownerDocument.body)}
  </>;
}
