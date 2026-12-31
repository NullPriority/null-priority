import { useCompanionWindow } from "./useCompanionWindow";
import { createPortal } from "react-dom";
import { type CSSProperties, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { asList, asRecord, cardName, CardInspector, type CardViewerContents } from "./CardSurface";
import type { JsonValue } from "./generated/protocol";
import type { ProjectedView } from "./protocol";
import { LiveInspectionUpdate } from "./table/inspection/LiveInspectionUpdate";
import { RelatedCardViewer } from "./table/inspection/RelatedCardViewer";
import type { RelatedCard, RelatedCardGroup } from "./table/inspection/relatedCards";

const viewerContentsKey = "null-priority:meridian-viewer-contents:v1";
const viewerSizeKey = "null-priority:meridian-viewer-size:v1";
const viewerSizeOptions = {
  portrait: { label: "Card size", min: 35, max: 100 },
  rules: { label: "Rules text size", min: 85, max: 150 },
} as const;
type ViewerSizeOption = keyof typeof viewerSizeOptions;
type ViewerSize = Record<ViewerSizeOption, number>;
const defaultViewerSize: ViewerSize = { portrait: 100, rules: 100 };
const viewerSizeStep = 5;

function parseViewerContents(value: string | null): CardViewerContents {
  return value === "both" || value === "card" ? value : "text";
}

function storedViewerSize(): ViewerSize {
  try {
    const stored: unknown = JSON.parse(window.localStorage.getItem(viewerSizeKey) ?? "null");
    const read = (option: ViewerSizeOption) => {
      const value = asRecord(stored as JsonValue)[option];
      const { min, max } = viewerSizeOptions[option];
      return typeof value === "number" && value >= min && value <= max && value % viewerSizeStep === 0
        ? value : defaultViewerSize[option];
    };
    return { portrait: read("portrait"), rules: read("rules") };
  } catch {
    return defaultViewerSize;
  }
}

function ViewerSizeMenu({ size, onChange, onReset }: {
  size: ViewerSize;
  onChange: (option: ViewerSizeOption, value: number, adjust?: boolean) => void;
  onReset: () => void;
}) {
  const portrait = useRef<HTMLInputElement>(null);
  const rules = useRef<HTMLInputElement>(null);
  const summary = useRef<HTMLElement>(null);
  useEffect(() => {
    const inputs = [portrait.current, rules.current];
    function onWheel(event: WheelEvent) {
      const input = event.currentTarget as HTMLInputElement;
      if (input.ownerDocument.activeElement !== input || !event.deltaY
        || event.ctrlKey || event.metaKey || event.altKey || event.shiftKey) return;
      event.preventDefault();
      onChange(input === inputs[0] ? "portrait" : "rules", -Math.sign(event.deltaY) * viewerSizeStep, true);
    }
    for (const input of inputs) input?.addEventListener("wheel", onWheel, { passive: false });
    return () => { for (const input of inputs) input?.removeEventListener("wheel", onWheel); };
  }, [onChange]);

  return <details className="table-viewer-size" onKeyDown={event => {
    if (event.key !== "Escape" || !event.currentTarget.open) return;
    event.preventDefault();
    event.stopPropagation();
    event.currentTarget.open = false;
    summary.current?.focus();
  }}>
    <summary ref={summary} className="link-button">Size</summary>
    <div className="table-viewer-size-panel" role="group" aria-label="Card viewer size">
      {(["portrait", "rules"] as const).map(option => {
        const { label, min, max } = viewerSizeOptions[option];
        const value = option === "portrait" && size.portrait === 100 ? "Fit" : size[option] + "%";
        return <label key={option}>
          <span>{label}</span>
          <span aria-hidden="true">{value}</span>
          <input ref={option === "portrait" ? portrait : rules} type="range" min={min} max={max} step={viewerSizeStep}
            aria-label={label} aria-valuetext={value} value={size[option]}
            onChange={event => onChange(option, event.currentTarget.valueAsNumber)} />
        </label>;
      })}
      <button type="button" className="link-button" onClick={onReset}>Reset sizes</button>
    </div>
  </details>;
}

export function useViewerSizing(meridian: boolean, sessionOnly = false) {
  const [size, setSize] = useState(() => sessionOnly ? defaultViewerSize : storedViewerSize());
  const changeSize = useCallback((option: ViewerSizeOption, value: number, adjust = false) => {
    const { min, max } = viewerSizeOptions[option];
    setSize(previous => {
      const next = Math.min(max, Math.max(min, adjust ? previous[option] + value : value));
      return previous[option] === next ? previous : { ...previous, [option]: next };
    });
  }, []);
  useEffect(() => {
    if (!meridian || sessionOnly) return;
    try { window.localStorage.setItem(viewerSizeKey, JSON.stringify(size)); }
    catch { /* Keep the selected size for this session. */ }
  }, [meridian, sessionOnly, size]);
  return { size, changeSize, setSize, sessionOnly };
}

export function ViewerSizingSettings({sizing}: {sizing: ReturnType<typeof useViewerSizing>}) {
  return <ViewerSizeMenu size={sizing.size} onChange={sizing.changeSize}
    onReset={() => sizing.setSize(defaultViewerSize)} />;
}

export function TableCardViewer({ controlsFor, sizing, value, view, collapsed, onToggle, onExpand, onExpandRelated, onPin, pinned, meridian, relations, relatedFocus, locked }: {
  value: JsonValue | null;
  view: ProjectedView;
  controlsFor?: (card: JsonValue | undefined) => import("./table/inspection/InlineActivation").ActivationControls | undefined;
  sizing: ReturnType<typeof useViewerSizing>;
  collapsed: boolean;
  onToggle: () => void;
  onExpand: () => void;
  onExpandRelated?: (card:JsonValue)=>void;
  onPin?: (anchor: HTMLButtonElement) => void;
  pinned?: boolean;
  meridian?: boolean;
  locked?: boolean;
  relations?: ReadonlyMap<string, RelatedCardGroup>;
  relatedFocus?: JsonValue | null;
}) {
  const { host, open } = useCompanionWindow("Null Priority card viewer", "width=540,height=840");
  const activations = controlsFor?.(value);
  const hasCard = Object.keys(asRecord(value)).length > 0;
  const players = view.state.players;
  const battlefield = useMemo(() => meridian
    ? new Set(Object.values(asRecord(players)).flatMap(player => asList(asRecord(player).bf))) : undefined, [meridian, players]);
  const boardPrint = value !== null && Boolean(battlefield?.has(value));
  const [savedContents, setSavedContents] = useState<CardViewerContents>(() => {
    if (sizing.sessionOnly) return "text";
    try { return parseViewerContents(window.localStorage.getItem(viewerContentsKey)); }
    catch { return "text"; }
  });
  const { size, changeSize, setSize } = sizing;
  const viewerStyle = meridian ? {
    "--meridian-portrait-scale": size.portrait / 100,
    "--meridian-rules-scale": size.rules / 100,
  } as CSSProperties : undefined;
  const scaled = meridian && size.portrait < 100;
  const [windowContents, setWindowContents] = useState<CardViewerContents>("both");
  const selected = host ? windowContents : savedContents;
  const contents = meridian && !(activations && selected === "card") ? selected : "both";
  function selectContents(next: CardViewerContents) {
    if (host) { setWindowContents(next); return; }
    setSavedContents(next);
    if (sizing.sessionOnly) return;
    try { window.localStorage.setItem(viewerContentsKey, next); }
    catch { /* Keep the selected mode for this session. */ }
  }
  const contentsControl = meridian && <select className="table-viewer-contents" aria-label="Card viewer contents"
    value={contents} onChange={event => selectContents(parseViewerContents(event.currentTarget.value))}>
    <option value="both">Card + text</option>
    <option value="text">Text only</option>
    <option value="card">Card only</option>
  </select>;
  const sizeControl = meridian && <ViewerSizeMenu size={size} onChange={changeSize}
    onReset={() => setSize(defaultViewerSize)} />;
  const showDetails = meridian ? () => selectContents("both") : undefined;

  const focusRef = String(asRecord(relatedFocus ?? undefined).id ?? "");
  const focusedGroup = focusRef ? relations?.get(focusRef) : undefined;
  const [lastRelatedHost, setLastRelatedHost] = useState<string | undefined>();
  useEffect(() => {
    if (focusRef) setLastRelatedHost(focusedGroup?.host);
  }, [focusRef, focusedGroup?.host]);
  const group = focusedGroup ?? (!focusRef && lastRelatedHost ? relations?.get(lastRelatedHost) : undefined);
  const related: readonly RelatedCard[] | undefined = group?.cards ?? (
    meridian && value && asRecord(value).fd ? [{ card: value, kind: "host" }] : undefined
  );
  const reader = related && (contents !== "card" || asRecord(value ?? undefined).fd) &&
    <RelatedCardViewer controlsFor={controlsFor} key={group?.host ?? focusRef} cards={related} onExpand={onExpandRelated}
      selected={focusRef || group?.host || ""} view={view} grouped={Boolean(group)} showArt={contents !== "text"} />;
  const lockStatus = meridian && locked && <span className="table-viewer-lock" role="status">Locked</span>;
  const pinLabel = pinned ? "Unpin card" : "Pin card";
  const liveUpdate = meridian && <LiveInspectionUpdate value={boardPrint ? value : null} view={view} />;
  const popup = host && createPortal(<main className="popped-card-viewer" data-meridian-viewer={meridian || undefined}
    data-portrait-scaled={scaled || undefined} style={viewerStyle}>
    {meridian && <div className="table-viewer-tools">{contentsControl}{sizeControl}{lockStatus}
      {pinned && onPin && <button type="button" className="link-button" onClick={event => onPin(event.currentTarget)}>Unpin</button>}
    </div>}
    {liveUpdate}
    {reader || <CardInspector activations={activations} value={value} view={view} expanded showCurrentKeywords={meridian}
      contents={contents} onShowDetails={showDetails} boardPrint={boardPrint} artworkWidth={meridian ? 976 : 488} />}
  </main>, host);
  if (meridian && host) return popup;

  return <section className="table-card-viewer" aria-label="Card viewer" data-meridian-viewer={meridian || undefined}
    data-portrait-scaled={scaled || undefined} style={viewerStyle}>
    <div className="table-viewer-tools" data-testid={collapsed ? "card-inspector-collapsed" : undefined}>
      {meridian ? contentsControl : <button type="button" className="link-button" aria-expanded={!collapsed} onClick={onToggle}>
        {collapsed ? "Open card viewer" : "Collapse viewer"}
      </button>}
      {lockStatus}
      {onPin && hasCard && <button type="button" className="link-button" aria-label={meridian ? pinLabel : undefined}
        title={pinned ? "Unpin and follow hovered cards" : "Keep this card visible when you move away"}
        aria-pressed={Boolean(pinned)} onClick={event => onPin(event.currentTarget)}>
        {meridian ? <svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill={pinned ? "currentColor" : "none"} stroke="currentColor" strokeWidth="1.8" strokeLinejoin="round"><path d="M14 3l7 7-3 1-5 5-1 4-8-8 4-1 5-5zM8 16l-6 6"/></svg> : pinLabel}
      </button>}
      <button type="button" className="link-button" data-card-viewer-open title="Open card viewer in a separate window" aria-label={meridian ? "Open in window" : undefined} onClick={() => { setWindowContents("both"); open(); }}>
        {meridian ? <svg width="17" height="17" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"><path d="M10 5H4v15h15v-6M13 4h7v7M20 4 10 14"/></svg> : "Open in window"}
      </button>
    </div>
    {liveUpdate}
    {reader || ((meridian || !collapsed) && (!host || Boolean(onPin)) && hasCard &&
      <CardInspector activations={activations} value={value} view={view} onExpand={onExpand} showCurrentKeywords={meridian} scrollable={meridian}
        contents={contents} onShowDetails={showDetails} boardPrint={boardPrint} artworkWidth={meridian ? 976 : 488} />)}
    {popup}
  </section>;
}


export function usePinnedTableViewer(view: ProjectedView | null, visible: Map<string, JsonValue>, inspected: JsonValue | null, enabled = true) {
  const [ref, setRef] = useState<string | null>(null);
  const stack = asList(view?.state.stack);
  const findVisible = (cardRef: string) => visible.get(cardRef) ?? stack.find((card) => asRecord(card).id === cardRef);
  const pinned = ref ? findVisible(ref) : undefined;
  const hovered = asRecord(inspected ?? undefined).id;
  const ownSeat = view?.principal.startsWith("pilot:") ? view.principal.slice(6) : "";
  const fallback = asList(asRecord(asRecord(view?.state.players)[ownSeat]).hand)[0];
  const selected = typeof hovered === "string" && findVisible(hovered) ? hovered : asRecord(fallback).id;

  useEffect(() => {
    if (!enabled) return;
    let plainAlt = false;
    const modalOpen = () => Boolean(document.querySelector("dialog:modal, [aria-modal='true']"));
    function keydown(event: KeyboardEvent) {
      if (event.key === "Escape" && ref && !modalOpen()) {
        event.preventDefault();
        setRef(null);
      }
      if (event.key !== "Alt") {
        plainAlt = false;
        return;
      }
      if (event.repeat) return;
      plainAlt = !event.ctrlKey && !event.metaKey && !event.shiftKey && !event.isComposing && !modalOpen();
    }
    function keyup(event: KeyboardEvent) {
      if (event.key !== "Alt") return;
      if (plainAlt && (ref || typeof selected === "string")) {
        event.preventDefault();
        setRef(ref ? null : typeof selected === "string" ? selected : null);
      }
      plainAlt = false;
    }
    const cancel = () => { plainAlt = false; };
    window.addEventListener("keydown", keydown);
    window.addEventListener("keyup", keyup);
    window.addEventListener("blur", cancel);
    return () => {
      window.removeEventListener("keydown", keydown);
      window.removeEventListener("keyup", keyup);
      window.removeEventListener("blur", cancel);
    };
  }, [enabled, ref, selected]);

  const close = () => setRef(null);
  return { pinned, close };
}

export function PinnedTableViewer({ value, view, onClose }: {
  value: JsonValue;
  view: ProjectedView;
  onClose: () => void;
}) {
  return <aside className="pinned-table-viewer" aria-label={["Pinned card viewer", cardName(value)].join(" · ")}>
    <div className="pinned-viewer-toolbar">
      <strong>Pinned card viewer</strong>
      <button type="button" className="secondary-button" aria-keyshortcuts="Alt" onClick={onClose}>Unpin</button>
    </div>
    <CardInspector value={value} view={view} />
  </aside>;
}
