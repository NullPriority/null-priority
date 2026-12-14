import { CardMention } from "./table/inspection/CardMention";
import { Fragment, useLayoutEffect, useMemo, useRef, useState } from "react";
import { asList, asRecord, cardName, CardArtworkThumbnail, CardTile } from "./CardSurface";
import { CardPageControls } from "./CardPages";
import type { JsonValue } from "./generated/protocol";
import type { ProjectedView } from "./protocol";
import type { TableObjectSelection } from "./PublicActionDraft";
import { modeLabel, visibleObjectLabel } from "./tablePresentation";
import { SeatLabel, tableSeat } from "./SeatLabel";
import "./stack-trace.css";
import compactStyles from "./tabletop/meridianStack.module.css";

const manaColors = { W: "white", U: "blue", B: "black", R: "red", G: "green", C: "colorless" };
const originNames: Readonly<Record<string, string>> = {
  battlefield: "Battlefield", command: "Command zone", exile: "Exile", graveyard: "Graveyard",
  hand: "Hand", library: "Library", stack: "Stack",
};

function paidCosts(value: JsonValue | undefined): string[] {
  const paid = asRecord(value);
  const result = [];
  if (paid.mana && typeof paid.mana === "object") {
    const mana = asRecord(paid.mana);
    const amounts = Object.entries(manaColors).flatMap(([symbol, color]) => {
      const amount = mana[symbol];
      return typeof amount === "number" && amount > 0 ? [`${amount} ${color}`] : [];
    });
    result.push(amounts.length ? amounts.join(", ") + " mana" : "0 mana");
  }
  for (const [field, singular, plural] of [
    ["life", "life", "life"], ["energy", "energy", "energy"],
    ["objects", "cost object", "cost objects"], ["taps", "object tapped", "objects tapped"],
    ["counters_removed", "counter removed", "counters removed"],
  ]) {
    const amount = paid[field];
    if (typeof amount === "number" && amount > 0) result.push(`${amount} ${amount === 1 ? singular : plural}`);
  }
  return result;
}

const targetZones = { bf: "battlefield", gy: "graveyard", ex: "exile", cmd: "command zone" };

function visibleStackTargetCards(players: JsonValue | undefined): Map<string, string> {
  const labels = new Map<string, string>();
  for (const [seat, player] of Object.entries(asRecord(players))) {
    for (const [zone, location] of Object.entries(targetZones)) {
      const grouped = new Map<string, string[]>();
      for (const card of asList(asRecord(player)[zone])) {
        const ref = asRecord(card).id;
        if (typeof ref !== "string") continue;
        const name = cardName(card);
        const copies = grouped.get(name) ?? [];
        copies.push(ref);
        grouped.set(name, copies);
      }
      for (const [name, refs] of grouped) {
        refs.forEach((ref, index) => labels.set(ref, `${name} (Seat ${seat}’s ${location}${
          refs.length > 1 ? `, copy ${index + 1} of ${refs.length}` : ""
        })`));
      }
    }
  }
  return labels;
}

export function StackPanel({ stack, view, labelFor, rowLabel = labelFor, positions, targets, onFocusItem, onMinimize, onInspect, onOpenInspector,
  selection, traceRef, onTraceItem, compact = false }: {
  stack: JsonValue[];
  view: ProjectedView;
  labelFor: (ref: string) => string;
  rowLabel?: (ref: string) => string;
  positions: ReadonlyMap<string, number>;
  targets: string[];
  onFocusItem: (ref: string) => void;
  onMinimize?: () => void;
  onInspect: (card: JsonValue) => void;
  onOpenInspector?: (card: JsonValue) => void;
  selection?: TableObjectSelection | null;
  traceRef?: string;
  onTraceItem?: (ref: string) => void;
  compact?: boolean;
}) {
  const targetCards = useMemo(() => visibleStackTargetCards(view.state.players), [view.state.players]);
  const rows = useRef(new Map<string, HTMLLIElement>());
  const list = useRef<HTMLOListElement>(null);
  const focusAfterPaging = useRef<{ ref: string; source: string } | null>(null);
  const [pageStarts, setPageStarts] = useState<number[]>([0]);
  const [pageAnchor, setPageAnchor] = useState(0);
  const ids = stack.map((item, index) => String(asRecord(item).id ?? index));
  const traced = stack.find((item) => asRecord(item).id === traceRef);
  const order = ids.join(",");
  const top = ids[0];
  const pages = pageStarts.filter((offset) => offset === 0 || offset < stack.length);
  const page = pages.filter((offset) => offset <= pageAnchor).length - 1;
  const first = compact ? 0 : pages[page];
  const last = compact ? stack.length : pages[page + 1] ?? stack.length;
  const incoming = new Map<string, string[]>();
  const controllers = new Map<string, string>();
  for (const item of stack) {
    const object = asRecord(item);
    const controller = tableSeat(object.ctl);
    if (controller) controllers.set(String(object.id), controller);
    for (const ref of new Set(asList(object.targets).map(String))) {
      if (!positions.has(ref)) continue;
      const sources = incoming.get(ref) ?? [];
      sources.push(String(object.id));
      incoming.set(ref, sources);
    }
  }

  useLayoutEffect(() => setPageAnchor(0), [top]);
  useLayoutEffect(() => {
    if (traceRef && traced === undefined) onTraceItem?.("");
  }, [traceRef, traced, onTraceItem]);

  useLayoutEffect(() => {
    const viewport = list.current;
    if (compact || !viewport) return;
    const window = viewport.ownerDocument.defaultView!;
    let frame = 0;
    const update = () => {
      frame = 0;
      if (!viewport.clientHeight) return;
      const style = window.getComputedStyle(viewport);
      // A short last page should not become the packing budget for every page.
      const cap = style.maxHeight.endsWith("px") ? parseFloat(style.maxHeight) : viewport.clientHeight;
      const available = cap - (parseFloat(style.paddingTop) || 0) - (parseFloat(style.paddingBottom) || 0);
      const gap = parseFloat(style.rowGap) || 0;
      const starts = [0];
      let used = 0;
      order.split(",").forEach((ref, index) => {
        const height = rows.current.get(ref)?.offsetHeight ?? 0;
        if (used > 0 && used + gap + height > available + 0.5) {
          starts.push(index);
          used = 0;
        }
        used += height + (used > 0 ? gap : 0);
      });
      setPageStarts((current) => current.length === starts.length && current.every((start, index) => start === starts[index])
        ? current : starts);
    };
    const observer = new ResizeObserver(() => {
      if (!frame) frame = window.requestAnimationFrame(update);
    });
    observer.observe(viewport);
    rows.current.forEach((row) => observer.observe(row));
    update();
    return () => {
      window.cancelAnimationFrame(frame);
      observer.disconnect();
    };
  }, [compact, order]);

  useLayoutEffect(() => {
    const focus = focusAfterPaging.current;
    if (!focus) return;
    const row = rows.current.get(focus.ref);
    if (row && !row.classList.contains("stack-off-page")) {
      row.focus({ preventScroll: true });
      onFocusItem(focus.source);
      focusAfterPaging.current = null;
    }
  }, [first, last, onFocusItem]);

  function showItem(ref: string, source: string) {
    const row = rows.current.get(ref);
    const position = positions.get(ref);
    if (!row || !position) return;
    if (compact) row.scrollIntoView({ block: "nearest" });
    if (position > first && position <= last) {
      row.focus({ preventScroll: true });
      onFocusItem(source);
    } else {
      focusAfterPaging.current = { ref, source };
      setPageAnchor(position - 1);
    }
  }

  function links(refs: string[], source: string, reverse = false) {
    return refs.map((ref, index) => <Fragment key={`${ref}:${index}`}>
      {index > 0 && ", "}
      {positions.has(ref) ? <button type="button" className="stack-link" data-seat={controllers.get(ref)}
        onClick={() => showItem(ref, reverse ? ref : source)}>{labelFor(ref)}</button>
        : tableSeat(ref) ? <SeatLabel seat={ref} /> : targetCards.get(ref) ?? labelFor(ref)}
    </Fragment>);
  }

  function phoneDetails(value:JsonValue,id:string,refs:string[]) {
    const trace=asRecord(asRecord(value).trace);
    const cost=paidCosts(trace.paid);
    const source=asRecord(trace.source);
    const from=typeof source.label==="string"?source.label:
      typeof trace.origin==="string"?originNames[trace.origin]:undefined;
    if(!refs.length && !cost.length && !from && !trace.copied)return null;
    return <dl className={compactStyles.mobileTargets} data-public-stack-detail>
      {!!refs.length && <><dt>{refs.length===1?"Target":"Targets"}</dt><dd>{links(refs,id)}</dd></>}
      {from && <><dt>From</dt><dd>{from}</dd></>}
      {trace.copied===true ? <><dt>Cost</dt><dd>Copied</dd></>
        : !!cost.length && <><dt>Paid</dt><dd>{cost.join(" · ")}</dd></>}
    </dl>;
  }

  function renderTrace() {
    if (traced === undefined || !traceRef || !onTraceItem) return null;
    const row = asRecord(traced);
    const trace = asRecord(row.trace);
    const origin = typeof trace.origin === "string" ? originNames[trace.origin] : undefined;
    const source = asRecord(trace.source);
    const spellOrigin = row.kind === "spell" && !source.label && origin;
    const refs = asList(row.targets).map(String);
    const costs = paidCosts(trace.paid);
    const modes = asList(row.modes).map(modeLabel);
    return <section className="stack-trace" aria-label="Selected stack trace" data-testid="stack-trace">
      <header>
        <strong>{labelFor(traceRef)}</strong>
        <button type="button" className="link-button" onClick={() => onTraceItem("")}>Clear trace</button>
      </header>
      <dl>
        {typeof row.x === "number" && <><dt>Chosen X</dt><dd>X = {row.x}</dd></>}
        {!!modes.length && <><dt>Modes</dt><dd>{modes.join(" · ")}</dd></>}
        <dt>Source</dt>
        <dd>
          {typeof source.label === "string" && typeof source.ref === "string"
            ? <CardMention cardRef={source.ref}>{source.label}</CardMention>
            : typeof source.label === "string" ? source.label : spellOrigin || "Public source unavailable"}
          {origin && !spellOrigin ? <small> · {origin}</small> : null}
        </dd>
        <dt>Targets</dt><dd>{refs.length ? links(refs, traceRef) : "None"}</dd>
        <dt>Paid costs</dt>
        <dd>{trace.copied === true ? "Copy placed without payment"
          : costs.length ? costs.join(" · ") : "No public payment record"}</dd>
      </dl>
    </section>;
  }

  return <section className={compact ? "stack-panel " + compactStyles.stack : "stack-panel"} id="match-stack" aria-label="Stack" data-testid="stack-panel">
    <header>
      <strong>Stack</strong>
      {onMinimize && <button type="button" className="link-button" aria-label="Minimize stack" onClick={onMinimize}>Minimize</button>}
    </header>
    {renderTrace()}
    {!compact && <CardPageControls label="Stack" page={page} pages={pages.length} onPage={(next) => setPageAnchor(pages[next])} />}
    {stack.length > 0 ? <ol ref={list} className="stack-items" aria-label="Next to resolve first">
      {stack.map((item, index) => {
        const object = asRecord(item);
        const refs = asList(object.targets).map(String);
        const modes = asList(object.modes).map(modeLabel);
        const id = String(object.id ?? index);
        const sources = incoming.get(id) ?? [];
        const targetNames = refs.map(ref => positions.has(ref) ? rowLabel(ref)
          : tableSeat(ref) ? "Seat " + ref : targetCards.get(ref) ?? labelFor(ref));
        const targetText = targetNames.join(", ");
        const firstTarget = targetNames[0]?.replace(/ \(Seat ([A-D])’s battlefield(, copy (\d+) of \d+)?\)$/, (_, seat, _copy, index) =>
          " · " + seat + (index ? " #" + index : ""));
        const kind = typeof object.kind === "string" ? object.kind.replaceAll("_", " ") : "stack item";
        const exileCast = object.kind === "spell" && asRecord(object.trace).origin === "exile";
        const offPage = index < first || index >= last;
        return <li className={`stack-row${index === 0 ? " resolves-next" : ""}${targets.includes(id) ? " targeted-stack-row" : ""}${traceRef === id ? " traced-stack-row" : ""}${offPage ? " stack-off-page" : ""}`}
          key={id} tabIndex={-1} aria-hidden={offPage || undefined} data-stack-ref={id} data-seat={controllers.get(id)} ref={(node) => {
            if (node) rows.current.set(id, node);
            else rows.current.delete(id);
          }}
          onMouseEnter={() => { onFocusItem(compact || refs.length ? id : ""); if (compact) onInspect(item); }}
          onMouseLeave={() => onFocusItem("")}
          onFocus={() => { onFocusItem(compact || refs.length ? id : ""); if (compact) onInspect(item); }}
          onBlur={(event) => {
            if (!event.currentTarget.contains(event.relatedTarget)) onFocusItem("");
          }}>
          {compact ? <div className={compactStyles.line}>
            <span className="stack-position" aria-label={index === 0 ? "Next to resolve" : undefined}>#{index + 1}</span>
            <button type="button" className={compactStyles.item} title={targetText ? labelFor(id) + " → " + targetText : labelFor(id)}
              aria-description={targetText ? "Targets " + targetText : undefined}
              aria-label={(selection?.refs.includes(id) ? "Select " : "Inspect ") + labelFor(id)}
              aria-pressed={selection?.refs.includes(id) ? selection.selected.includes(id) : undefined}
              onClick={() => {
                if (selection?.refs.includes(id)) selection.select(id);
                else if (onTraceItem) { onInspect(item); onTraceItem(traceRef === id ? "" : id); }
                else onOpenInspector?.(item);
              }}>
              <span className={compactStyles.art} data-stack-spell-anchor aria-hidden="true">
                <CardArtworkThumbnail value={item} view={view} size="small" />
              </span>
              <span className={compactStyles.description}><span>{rowLabel(id)}</span>
                {targetText && <small data-stack-target-summary>→ {firstTarget}{refs.length > 1 && " +" + (refs.length - 1)}</small>}
              </span>
              {typeof object.x === "number" && <b className={compactStyles.x} data-chosen-x={object.x}>X = {object.x}</b>}
            </button>
            {controllers.has(id) && <span className="seat-label" data-seat={controllers.get(id)}
              aria-label={`Seat ${controllers.get(id)}`}>{controllers.get(id)}</span>}
            {onTraceItem && <button type="button" className="link-button" aria-label={`Trace ${labelFor(id)}`}
              aria-pressed={traceRef === id} onClick={() => onTraceItem(traceRef === id ? "" : id)}>Trace</button>}
            {index===0 && !traced && phoneDetails(item,id,refs)}
          </div> : <>
          <div className="stack-row-caption">
            <span className="stack-position">#{index + 1}</span>
            <SeatLabel seat={controllers.get(id)} />
            <small>{kind}</small>
            {exileCast && <span className="stack-cast-origin">Cast from exile</span>}
            {index === 0 && <strong>Next to resolve</strong>}
            {onTraceItem && <button type="button" className="link-button" aria-label={`Trace ${labelFor(id)}`}
              aria-pressed={traceRef === id} onClick={() => onTraceItem(traceRef === id ? "" : id)}>Trace</button>}
          </div>
          <CardTile value={item} view={view} compact targetLabel={labelFor} showPrintedCost={object.kind === "spell"}
            onInspect={onInspect} onOpenInspector={onOpenInspector} inspectOnActivate={!selection}
            highlight={targets.includes(id)} previewOnHover={refs.length === 0}
            selected={selection?.selected.includes(id)}
            choice={selection?.refs.includes(id) ? {
              label: labelFor(id), selected: selection.selected.includes(id), select: () => selection.select(id),
            } : undefined} />
          {object.label && object.label !== object.n
            && !(object.kind === "spell_copy" && object.label === `${object.n} copy`)
            ? <strong>{visibleObjectLabel(String(object.label), (ref) => {
              const source = asRecord(asRecord(object.trace).source);
              if (source.ref === ref && typeof object.n === "string" && object.n !== "?") return object.n;
              const name = labelFor(ref);
              return name === "Unavailable object" || name === "?" ? undefined : name;
            })}</strong> : null}
          {refs.length > 0 && <p className="stack-relationship stack-announced-targets" data-testid="stack-announced-targets">
            <strong>{refs.length === 1 ? "Target:" : "Targets:"}</strong>{" "}{links(refs, id)}
          </p>}
          {sources.length > 0 && <p className="stack-relationship">Targeted by {links(sources, id, true)}</p>}
          {modes.length > 0 && <p>{modes.join(" · ")}</p>}
          {object.x != null && <p>X = {String(object.x)}</p>}
          </>}
        </li>;
      })}
    </ol> : <p className="stack-empty">The stack is empty</p>}
  </section>;
}
