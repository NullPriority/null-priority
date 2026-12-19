import { Fragment, useId, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { CardArtworkThumbnail } from "../../CardSurface";
import { LoyaltyIcon, loyaltyRule, ManaText } from "../../ManaText";
import type { JsonValue } from "../../generated/protocol";
import { placeInspectionPreview } from "./previewPlacement";
import { durationLabel, externalRuleChanges, paragraphs, publicSource, ruleGroups, ruleLines, sourceHighlight, type InspectionView, type Row } from "./ruleChanges";
import { CardMention } from "./CardMention";
import { followSlab, slabOutline } from "../../tabletop/scene/slabProjection";
import "./rule-changes.css";
import { InlineActivation, placeActivations, type ActivationControls } from "./InlineActivation";

type Target = { node: HTMLElement; point?: { x: number; y: number } };

function SourcePreview({ id, target, source, view, reason }: {
  id: string; target: Target; source: Row; view: InspectionView; reason: Row;
}) {
  const panel = useRef<HTMLElement>(null);
  const doc = target.node.ownerDocument;
  const lines = paragraphs(String(source.o ?? ""));
  const highlight = sourceHighlight(reason, lines);
  const seat = String(reason.seat ?? source.sourceSeat ?? source.ctl ?? "");
  const zone = String(source.sourceZone ?? "");
  const ref = String(source.id ?? "");
  const location = ({bf:"Battlefield", gy:"Graveyard", ex:"Exile", cmd:"Command zone"} as Record<string,string>)[zone];
  useLayoutEffect(() => {
    if (!ref || !zone) return;
    // The React tree can be portalled into a second window. The table stays
    // in the owning application document.
    const field = document.querySelector<HTMLElement>("#meridian-battlefield");
    const card = zone === "bf" ? field?.querySelector<HTMLElement>(
      '[data-scene-key][data-card-ref="' + CSS.escape(ref) + '"]')
      : field?.querySelector<HTMLElement>('[data-seat="' + CSS.escape(String(source.sourceSeat)) +
        '"] [data-zone-well="' + CSS.escape(zone) + '"]');
    if (!field || !card) return;
    const canvas = field.querySelector<HTMLCanvasElement>("[data-field-paint] canvas");
    card.setAttribute("data-effect-source", "");
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    const edge = document.createElementNS(svg.namespaceURI!, "path");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("data-effect-outline", "");
    svg.style.cssText = "position:fixed;inset:0;width:100vw;height:100vh;pointer-events:none;z-index:2147483645;overflow:visible";
    edge.setAttribute("fill","none");
    edge.setAttribute("stroke","#ffe19a");
    edge.setAttribute("stroke-width","3");
    edge.setAttribute("style","filter:drop-shadow(0 0 4px #ffa934)");
    svg.appendChild(edge);
    // Paint behind the floating inspector so a covered source cannot draw
    // through the rules being read. Keep the pointer on its original target.
    const modal = document.querySelector("dialog[open]:modal");
    if (!modal) svg.style.zIndex = "3";
    (modal ?? field).appendChild(svg);
    const box = () => {
      const rect = canvas?.getBoundingClientRect();
      const origin = svg.getBoundingClientRect();
      return rect && {left:rect.left-origin.left, top:rect.top-origin.top, width:rect.width, height:rect.height};
    };
    let rect = box();
    const observer = new ResizeObserver(() => {rect = box();});
    if (canvas) observer.observe(canvas);
    const stop = canvas && field.dataset.fieldRenderer === "webgl" && card.dataset.sceneKey
      ? followSlab(canvas, card.dataset.sceneKey, quad => {
          if (!rect) return;
          const d = slabOutline(quad, rect, 4);
          edge.setAttribute("d", d);
          card.toggleAttribute("data-effect-projected", !!d);
        }) : undefined;
    return () => {
      stop?.();
      observer.disconnect();
      svg.remove();
      card.removeAttribute("data-effect-source");
      card.removeAttribute("data-effect-projected");
    };
  }, [zone, ref, source.sourceSeat]);
  useLayoutEffect(() => {
    const node = panel.current;
    const win = doc.defaultView;
    if (!node || !win) return;
    const place = () => {
      const anchor = target.node.getBoundingClientRect();
      const room = { left: 8, top: 8, right: win.innerWidth - 8, bottom: win.innerHeight - 8 };
      const block = target.node.closest(".inspector-text, [data-related-kind]")?.getBoundingClientRect();
      const group = target.node.closest("p, li")?.getBoundingClientRect();
      const placeNear = (bounds: DOMRect) => placeInspectionPreview(room, bounds, [], 320, node.scrollHeight + 4, target.point);
      const beside = block && placeNear(block);
      const box = beside && beside.width >= 250 && beside.maxHeight >= Math.min(node.scrollHeight, 300)
        ? beside : placeNear(group ?? anchor) ?? placeNear(anchor);
      if (box) Object.assign(node.style, { width: box.width + "px", maxHeight: box.maxHeight + "px",
        left: box.left + "px", top: box.top + "px" });
      else Object.assign(node.style, { width: "calc(100vw - 16px)", left: "8px", maxHeight: "45vh",
        top: anchor.top > win.innerHeight / 2 ? "8px" : "52vh" });
      const hit = node.querySelector<HTMLElement>("[data-source-highlight]");
      if (hit) node.scrollTop = hit.offsetTop - (node.clientHeight - hit.offsetHeight) / 2;
    };
    const observer = new win.ResizeObserver(place);
    observer.observe(node);
    place();
    win.addEventListener("resize", place);
    doc.addEventListener("scroll", place, true);
    return () => {
      observer.disconnect();
      win.removeEventListener("resize", place);
      doc.removeEventListener("scroll", place, true);
    };
  }, [doc, target, highlight]);
  return createPortal(<aside ref={panel} id={id} role="tooltip" className="rule-source-preview"
    data-testid="rule-source-preview">
    {(seat || location) && <div className="rule-source-meta">
      {[seat && "Seat " + seat, location && source.sourceSeat && source.sourceSeat !== seat
        ? "Seat " + source.sourceSeat + "’s " + location.toLowerCase() : location, reason.operation === "damage" &&
        String(reason.amount) + (reason.combat ? " combat damage" : " damage")].filter(Boolean).join(" · ")}
    </div>}
    <div className="rule-source-heading">
      {source.cid && <CardArtworkThumbnail value={source} view={view} size="small" absolute />}
      <div><strong>{String(source.n)}</strong>
        {source.m && <ManaText text={String(source.m)} />}
        {source.t && <small>{String(source.t)}</small>}</div>
    </div>
    {durationLabel(reason.duration) && <small>{durationLabel(reason.duration)[0].toUpperCase() + durationLabel(reason.duration).slice(1)}</small>}
    {lines.map((text, i) => <p key={i} data-source-highlight={text === highlight || undefined}
      data-source-muted={Boolean(highlight && text !== highlight) || undefined}><ManaText text={text} /></p>)}
  </aside>, target.node.closest("dialog[open]") ?? doc.body);
}

export function ChangeText({ view, reason, children, change, label, stat }: {
  view: InspectionView; reason?: Row; children: ReactNode; change?: string; label?: string; stat?: boolean;
}) {
  const [target, setTarget] = useState<Target>();
  const id = useId();
  const source = reason && (publicSource(reason, view) ?? (stat || reason.operation === "damage" ? {
    n: reason.source || (reason.operation === "counters" ? "Counters" : "Source unavailable"),
    o: label ?? "",
  } : undefined));
  const Tag = change === "removed" ? "del" : change === "added" ? "ins" : "span";
  const statDelta = stat && reason && ["counters", "modify_power_toughness"].includes(String(reason.operation))
    ? [reason.p, reason.q].filter((n): n is number => typeof n === "number" && n !== 0) : [];
  const direction = statDelta.length && statDelta.every(n => n > 0) ? "increase"
    : statDelta.length && statDelta.every(n => n < 0) ? "decrease" : undefined;
  return <Tag data-rule-change={change} data-stat-change={stat ? direction ?? "other" : undefined} aria-label={label}
    tabIndex={source ? 0 : undefined} aria-describedby={source && target ? id : undefined}
    onPointerEnter={event => source && setTarget({ node: event.currentTarget, point: { x: event.clientX, y: event.clientY } })}
    onPointerLeave={event => { if (!event.currentTarget.matches(":focus-visible")) setTarget(undefined); }}
    onFocus={event => source && setTarget({ node: event.currentTarget })}
    onBlur={() => setTarget(undefined)}
    onKeyDown={event => {
      if (target && event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        setTarget(undefined);
      }
    }}>
    {children}
    {reason && source && target && <SourcePreview target={target} view={view} source={source} reason={reason} id={id} />}
  </Tag>;
}

function caption(reason: Row) {
  return [reason.origin === "counter" ? "Keyword counter" : reason.operation === "mutate" ? "Mutate" : reason.origin === "replacement" ? (reason.mechanic === "Riot" ? "Riot replacement" : "Replacement") : "",
    reason.source, durationLabel(reason.duration)].filter(Boolean).join(" · ");
}

export function RuleChanges({ view, display, oracle, printed, loyalty, keywords, baseline, activations }: {
  activations?: ActivationControls;
  view: InspectionView; display: Row; oracle: string; printed: string; loyalty: boolean;
  keywords?: JsonValue; baseline?: JsonValue;
}) {
  const lines = ruleLines(display, oracle, printed, keywords, baseline);
  const groups = ruleGroups(lines);
  const modifiers = externalRuleChanges(display);
  const { inline, extra } = placeActivations(activations?.rows ?? [], display.text_mode === "unavailable" ? [] : groups);
  const active = lines.some(line => line.keyword && line.change !== "removed");
  return <section className="oracle-rules merged-rules" aria-label={display.text_mode ? "Current rules text" : "Oracle text"}>
    {modifiers.length > 0 && <ul className="rule-modifiers" aria-label="Active restrictions and requirements">
      {modifiers.map((reason, index) => {
        const op = String(reason.operation ?? "");
        const category = typeof reason.category === "string" ? reason.category : undefined;
        const resolved = publicSource(reason, view);
        const sourceName = typeof resolved?.n === "string" ? resolved.n
          : typeof reason.source === "string" && reason.source ? reason.source : undefined;
        const sourceRef = typeof resolved?.id === "string" ? resolved.id
          : typeof reason.source_ref === "string" && reason.source_ref ? reason.source_ref : undefined;
        const duration = durationLabel(reason.duration);
        return <li key={JSON.stringify([index, op, reason.value, reason.source_ref, reason.duration])}
          className="rule-modifier" data-rule-modifier={op} data-rule-category={category}>
          <ChangeText view={view} reason={reason} label={sourceName ? `${String(reason.value)} — ${sourceName}` : String(reason.value)}>
            <ManaText text={String(reason.value)} />
          </ChangeText>
          {sourceName && <span className="rule-modifier-source">
            {" — "}
            {resolved && sourceRef
              ? <CardMention cardRef={sourceRef}>{sourceName}</CardMention>
              : sourceName}
          </span>}
          {duration && <small className="rule-modifier-duration"> ({duration})</small>}
        </li>;
      })}
    </ul>}
    {display.text_mode === "unavailable" && <small>Current rules text is incomplete.</small>}
    {Array.isArray(display.components) && <small className="rule-composition">Mutated · {display.components.length} cards</small>}
    <div aria-label={active ? "Current abilities" : undefined}>
      {groups.map((group, index) => {
        const row = inline.get(index);
        if (row && activations) return <InlineActivation key={row.ref} row={row}
          controls={activations} added={group[0].change === "added"} />;
        const cost = loyalty && loyaltyRule(group[0].text);
        const reasons = new Map(group.flatMap(line => line.reasons ?? [])
          .map(reason => [JSON.stringify([reason.source_ref, caption(reason)]), reason]));
        return <p key={JSON.stringify([index, group])} className={cost ? "oracle-loyalty-ability" : undefined}>
          {cost && <LoyaltyIcon value={cost.cost} />}
          {group.map(({ text, change, keyword, reasons }, i) => {
            const label = change === "removed" ? "Lost abilities" : "Gained abilities";
            return <Fragment key={i}>
              {i > 0 && " · "}
              {change ? <ChangeText view={view} change={change} reason={reasons?.[0]} label={keyword ? label : undefined}>
                <ManaText text={cost ? cost.text : text} />
              </ChangeText> : <ManaText text={cost ? cost.text : text} />}
            </Fragment>;
          })}
          {[...reasons].map(([key, reason]) => !publicSource(reason, view) && caption(reason) && <span className="rule-cause" key={key}>
            <ChangeText view={view} reason={reason}>{caption(reason)}</ChangeText>
          </span>)}
        </p>;
      })}
    </div>
    {activations && extra.length > 0 && <div aria-label="Additional abilities">
      {extra.map((row, i) => <InlineActivation key={row.ref || i} row={row} controls={activations} />)}
    </div>}
    {display.text_mode === "override" && !display.text && !active && !extra.length && <small>No current rules text.</small>}
  </section>;
}
