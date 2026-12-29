import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import { createPortal } from "react-dom";
import { CardArtworkThumbnail } from "../CardSurface";
import { ManaText, spokenMana } from "../ManaText";
import type { ProjectedView } from "../protocol";
import type { HandFanEntry } from "./selectHandFan";
import { overPlayArea } from "./handDrop";
import { MeridianOfferPicker } from "./MeridianOfferPicker";
import styles from "./meridianOfferRail.module.css";

type OfferGroup = { key: string; title: string; entries: HandFanEntry[] };

export function offerGroups(entries: readonly HandFanEntry[], seat: string): OfferGroup[] {
  const groups = new Map<string, OfferGroup>();
  for (const entry of entries) {
    if (!entry.area) continue;
    const key = entry.seat + ":" + entry.area;
    const group = groups.get(key);
    if (group) group.entries.push(entry);
    else groups.set(key, {
      key,
      title: entry.seat === seat ? entry.area : "Seat " + entry.seat + " · " + entry.area,
      entries: [entry],
    });
  }
  return [...groups.values()];
}

export function MeridianOfferRail({ groups, command, view, enabled, selectedRef, onActivate, onInspect, onDrop }: {
  groups: readonly OfferGroup[];
  command?: boolean;
  view: Pick<ProjectedView, "tokenArt">;
  enabled: boolean;
  selectedRef: string;
  onActivate: (entry: HandFanEntry) => void;
  onInspect: (entry: HandFanEntry | null, anchor: HTMLButtonElement) => void;
  onDrop: (entry: HandFanEntry, x: number, y: number) => boolean;
}) {
  const rail = useRef<HTMLDivElement>(null);
  const launcher = useRef<HTMLButtonElement>(null);
  const leaveTimer = useRef<number | undefined>(undefined);
  const [raised, setRaised] = useState<OfferLift>();
  const [lowering, setLowering] = useState<OfferLift>();
  const [overflow, setOverflow] = useState(false);
  const [picker, setPicker] = useState(false);
  const current = (lift?: OfferLift) => lift && groups.flatMap(group => group.entries).find(entry =>
    entry.id === lift.entry.id && entry.zone === lift.entry.zone && entry.seat === lift.entry.seat && entry.area === lift.entry.area);
  const active = current(raised);
  const leaving = current(lowering);
  useLayoutEffect(() => {
    if (raised && !active) {
      window.clearTimeout(leaveTimer.current);
      onInspect(null, raised.anchor);
      setRaised(undefined);
    }
  }, [raised, active, onInspect]);
  useEffect(() => () => window.clearTimeout(leaveTimer.current), []);
  useLayoutEffect(() => {
    if (raised?.entry.id === selectedRef) window.clearTimeout(leaveTimer.current);
  }, [raised?.entry.id, selectedRef]);

  useLayoutEffect(() => {
    const strip = rail.current;
    if (!strip) return;
    const measure = () => setOverflow(strip.scrollWidth > strip.clientWidth + 2);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(strip);
    return () => observer.disconnect();
  }, [groups]);

  useLayoutEffect(() => {
    const strip = rail.current;
    if (!raised || !active || !strip) return;
    const measure = () => {
      const next = measureLift(active, raised.anchor, strip);
      if (next) setRaised(next);
    };
    const observer = new ResizeObserver(measure);
    observer.observe(strip);
    observer.observe(raised.root);
    strip.addEventListener("scroll", measure, { passive: true });
    measure();
    return () => {
      observer.disconnect();
      strip.removeEventListener("scroll", measure);
    };
  }, [active, raised?.anchor]);

  function lift(entry: HandFanEntry, anchor: HTMLButtonElement) {
    window.clearTimeout(leaveTimer.current);
    if (raised?.entry.id === entry.id) return;
    const next = rail.current && measureLift(entry, anchor, rail.current);
    if (!next) return;
    setLowering(raised);
    setRaised(next);
    onInspect(entry, anchor);
  }

  function lower(anchor: HTMLButtonElement, wait = false) {
    if (raised?.anchor !== anchor || raised.entry.id === selectedRef) return;
    window.clearTimeout(leaveTimer.current);
    const release = () => {
      setLowering(raised);
      setRaised(undefined);
      onInspect(null, anchor);
    };
    if (wait) leaveTimer.current = window.setTimeout(release, 75);
    else release();
  }

  if (!groups.length) return null;
  return <section className={command ? styles.command : styles.zones} data-fan-occluder
    aria-label={command ? "Commander offers" : "Playable cards outside your hand"}>
    <div ref={rail} className={styles.strip}>
      {groups.map(group => <div key={group.key} className={styles.group} role="group" aria-label={group.title}
        data-long-cost={command && group.entries.some(entry => entry.offeredCost && !/^(?:\{[\w/]+\}){1,4}$/.test(entry.offeredCost)) || undefined}>
      <span className={styles.zone}>{group.title}</span>
      <div className={styles.cards}>
        {group.entries.map(entry => <OfferButton key={entry.id} entry={entry} view={view} enabled={enabled}
          raised={active?.id === entry.id} selected={entry.id === selectedRef} onActivate={onActivate}
          lift={lift} lower={lower} onDrop={onDrop} />)}
      </div>
      </div>)}
    </div>
    {overflow && <button type="button" ref={launcher} className={styles.expand} aria-haspopup="dialog"
      aria-label={command ? "Expand commander offers" : "Expand playable cards"}
      onClick={() => { if (raised) lower(raised.anchor); setPicker(true); }}>Expand</button>}
    {picker && <MeridianOfferPicker enabled={enabled} groups={groups} view={view} onActivate={onActivate} onDrop={onDrop}
      close={() => { setPicker(false); launcher.current?.focus({ preventScroll: true }); }} />}
    {leaving && lowering?.anchor.isConnected && lowering.entry.id !== active?.id &&
      createPortal(<LiftedOffer key={lowering.entry.id} lift={{ ...lowering, entry: leaving }} view={view} enabled={enabled}
        onLowered={() => setLowering(current => current === lowering ? undefined : current)} />, lowering.root)}
    {raised && active && createPortal(<LiftedOffer key={active.id} lift={{ ...raised, entry: active }}
      view={view} enabled={enabled} onEnter={() => window.clearTimeout(leaveTimer.current)}
      onLeave={() => lower(raised.anchor, true)} onActivate={() => onActivate(active)} />, raised.root)}
  </section>;
}

type OfferLift = Readonly<{
  entry: HandFanEntry;
  anchor: HTMLButtonElement;
  root: HTMLElement;
  style: CSSProperties;
}>;

function measureLift(entry: HandFanEntry, anchor: HTMLButtonElement, strip: HTMLElement): OfferLift | undefined {
  const root = strip.parentElement?.parentElement;
  const face = anchor.querySelector("[data-offer-face]");
  if (!root || !anchor.isConnected || !face) return;
  const card = face.getBoundingClientRect();
  const button = anchor.getBoundingClientRect();
  const field = root.getBoundingClientRect();
  const viewport = anchor.ownerDocument.defaultView!;
  const fanHeight = Math.min(Math.max(282, viewport.innerHeight * .262), viewport.innerHeight * .279);
  const desired = viewport.innerWidth > 1000 ? fanHeight * .715 * 1.68 : Math.max(196, card.width * 1.85);
  const alignBottom = entry.zone === "cmd" || entry.zone === "gy" || entry.zone === "ex";
  const fan = root.querySelector<HTMLElement>("[data-live-hand]");
  const handBottom = fan ? fan.getBoundingClientRect().bottom - Number(fan.dataset.liftInset) : viewport.innerHeight - 28;
  const bottom = alignBottom ? handBottom : button.top;
  const width = Math.min(desired, field.width - 12, (bottom - Math.max(0, field.top) - 34) * .715);
  if (width <= 0) return;
  const left = Math.max(6, Math.min(field.width - width - 6, card.left - field.left + (card.width - width) / 2));
  return {
    entry, anchor, root,
    style: {
      left, bottom: field.bottom - bottom, width,
      "--strip-overlap": `${Math.max(0, bottom - button.top)}px`,
      "--lift-gap": `${card.top - bottom}px`,
      "--lift-offset": `${card.left - field.left + card.width / 2 - left - width / 2}px`,
      "--lift-start": card.width / width,
    } as CSSProperties,
  };
}

function LiftedOffer({ lift, view, enabled, onEnter, onLeave, onActivate, onLowered }: {
  lift: OfferLift;
  view: Pick<ProjectedView, "tokenArt">;
  enabled: boolean;
  onEnter?: () => void;
  onLeave?: () => void;
  onActivate?: () => void;
  onLowered?: () => void;
}) {
  return <div className={styles.lifted} style={lift.style} aria-hidden="true" data-fan-occluder
    data-offer-lift={onLowered ? "lowering" : "raised"}
    data-fan-face={onLowered ? undefined : lift.entry.id}
    data-castable={enabled && lift.entry.castable || undefined} data-playable={enabled && lift.entry.playable || undefined}
    onMouseEnter={onEnter} onMouseLeave={onLeave} onClick={onActivate}
    onMouseDown={event => event.preventDefault()} onAnimationEnd={onLowered}>
    <div className={styles.liftedContent}>
      <div className={styles.liftedFace}><OfferArt entry={lift.entry} view={view} /></div>
      {lift.entry.offeredCost && <span className={styles.cost}><ManaText text={lift.entry.offeredCost} /></span>}
    </div>
  </div>;
}

function OfferButton({ entry, view, enabled, raised, selected, onActivate, onDrop, lift, lower }: {
  entry: HandFanEntry;
  view: Pick<ProjectedView, "tokenArt">;
  enabled: boolean;
  raised: boolean;
  selected: boolean;
  onActivate: (entry: HandFanEntry) => void;
  onDrop: (entry: HandFanEntry, x: number, y: number) => boolean;
  lift: (entry: HandFanEntry, anchor: HTMLButtonElement) => void;
  lower: (anchor: HTMLButtonElement, wait?: boolean) => void;
}) {
  const command = entry.zone === "cmd";
  const gesture = useRef<{ pointer: number; x: number; y: number; drop: typeof onDrop; moved: boolean } | undefined>(undefined);
  const suppressClick = useRef(false);
  const armed = useRef(false);
  const [drag, setDrag] = useState<{ x: number; y: number; ready: boolean }>();
  useLayoutEffect(() => {
    if (!raised || !enabled || !entry.playable) armed.current = false;
    if (!enabled || !entry.playable) cancel();
  }, [raised, enabled, entry.playable]);

  function cancel() {
    gesture.current = undefined;
    setDrag(undefined);
  }

  return <button type="button" className={styles.offer} data-zone-offer={entry.zone}
    data-card-ref={entry.id} data-castable={enabled && entry.castable || undefined}
    data-playable={enabled && entry.playable || undefined}
    data-raised={raised || undefined}
    aria-pressed={selected}
    aria-description={!enabled || !entry.playable ? "Inspect only. No action available." : undefined}
    aria-label={[entry.name, entry.origin, entry.offeredCost && spokenMana(entry.offeredCost)].filter(Boolean).join(", ")}
    data-dragging={Boolean(drag) || undefined}
    onPointerDown={event => {
      if (!command || !enabled || !entry.playable || !event.isPrimary || event.button !== 0) return;
      const anchor = event.currentTarget;
      suppressClick.current = false;
      lift(entry, anchor);
      anchor.setPointerCapture(event.pointerId);
      // Retain the original decision's drop handler so a new priority
      // window cannot accept a gesture started against an old offer.
      gesture.current = { pointer: event.pointerId, x: event.clientX, y: event.clientY, drop: onDrop, moved: false };
    }}
    onPointerMove={event => {
      const press = gesture.current;
      if (!press || event.pointerId !== press.pointer) return;
      const x = event.clientX, y = event.clientY;
      if (!press.moved && Math.hypot(x - press.x, y - press.y) < 8) return;
      press.moved = suppressClick.current = true;
      armed.current = false;
      setDrag({ x, y, ready: enabled && Boolean(entry.dropHint) && overPlayArea(event.currentTarget.ownerDocument, x, y) });
    }}
    onPointerUp={event => {
      const press = gesture.current;
      if (!press || event.pointerId !== press.pointer) return;
      cancel();
      if (press.moved && enabled && entry.playable) press.drop(entry, event.clientX, event.clientY);
    }}
    onPointerCancel={cancel} onLostPointerCapture={cancel}
    onKeyDown={event => {
      if (command && event.key === "Escape") {
        suppressClick.current = true;
        armed.current = false;
        cancel();
        lower(event.currentTarget);
      }
    }}
    onClick={event => {
      if (command && event.detail && suppressClick.current) return;
      lift(entry, event.currentTarget);
      if (command && event.detail && !armed.current) { armed.current = true; return; }
      armed.current = false;
      onActivate(entry);
    }}
    onFocus={event => { if (event.currentTarget.matches(":focus-visible")) lift(entry, event.currentTarget); }}
    onBlur={event => lower(event.currentTarget)}
    onMouseEnter={event => lift(entry, event.currentTarget)}
    onMouseLeave={event => {
      if (!event.currentTarget.matches(":focus-visible")) lower(event.currentTarget, true);
    }}>
    {drag && createPortal(<div className={styles.draggedOffer} style={{ left: drag.x, top: drag.y }} aria-hidden="true">
      <OfferArt entry={entry} view={view} />
      {drag.ready && <b data-drop-ready>{entry.dropHint}</b>}
    </div>, document.body)}
    {entry.offeredCost && <span className={styles.cost} data-testid="card-offer-cost"><ManaText text={entry.offeredCost} /></span>}
    <span className={styles.window} data-offer-face>
      <span className={styles.face} data-fan-face={raised ? undefined : entry.id}><OfferArt entry={entry} view={view} /></span>
    </span>
  </button>;
}

function OfferArt({ entry, view }: { entry: HandFanEntry; view: Pick<ProjectedView, "tokenArt"> }) {
  return <>
    <span className={styles.fallback}>{entry.name}</span>
    <CardArtworkThumbnail handPrint={entry.zone === "cmd"} value={entry.card} size="png" previewWidth={976} view={view} className={styles.art} />
  </>;
}
