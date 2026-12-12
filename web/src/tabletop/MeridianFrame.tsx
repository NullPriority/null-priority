import { Component, lazy, Suspense, useCallback, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { CommanderDamage } from "../TableStatus";
import { record } from "../choices";
import { useMatchBoardPrints } from "../MatchArtwork";
import type { JsonValue } from "../generated/protocol";
import type { TableObjectSelection } from "../PublicActionDraft";
import { OpponentZones } from "./OpponentZones";
import { CompactTableControls, CompactZones, useMeridianDisplay } from "./CompactTableControls";
import { SceneCardAnchor } from "./SceneCardAnchor";
import { liveBattlefieldGroup, selectBattlefieldGroup, type BattlefieldGroupSelection } from "./battlefieldGroup.ts";
import { combatHitCuesEnabled } from "./renderingOptions";
import { MeridianBattlefieldGroup, type GroupManaAction } from "./MeridianBattlefieldGroup";
import type { SeatAvatarObservation } from "./motion/seatAvatarMotion";
import portraits from "../../../docs/design/tabletop-ui-v2/avatars.webp";
import CueLayer from "./motion/CueLayer";
import { StackMotionLayer } from "./motion/StackMotionLayer";
import { ZoneMotionLayer } from "./motion/ZoneMotionLayer";
import { ArrivalOverlay } from "./motion/ArrivalOverlay";
import { usePermanentArrivals } from "./motion/usePermanentArrivals";
import type { ArrivalStyle } from "./arrivalAppearance";
import { OutcomeMotionLayer } from "./motion/OutcomeMotionLayer";
import { useSeatDepartures } from "./useSeatDepartures";
import { boardSeatKey, boardWellsKey, useBattlefieldKeyboard } from "./useBattlefieldKeyboard";
import type { OutSeat } from "./seatDeparture";
import type { BoardMotion } from "./motion/planCues";
import type { CombatContactDriver } from "./scene/CombatContacts";
import { dropOutline } from "./handDrop";
import { guideHeight, laneLabelHeight, layoutBoard, narrowLaneWidth, perspectiveBounds, perspectivePoint, placementFace, placementHasAction, type CardPlacement, type Rect, type SceneCard, type SceneSeat } from "./scene/boardLayout";
import styles from "./meridianFrame.module.css";

const BoardCanvas = lazy(() => import("./scene/BoardCanvas"));

type Props = Readonly<{
  seats: readonly SceneSeat[];
  ownSeat: string;
  out?: readonly OutSeat[];
  reconnectingSeats?: readonly string[];
  watching?: boolean;
  hand?: ReactNode;
  hasHandEntries?: boolean;
  handControls?: ReactNode;
  rail?: ReactNode;
  controls?: ReactNode;
  stackFocus?: JsonValue;
  choiceFocus?: string;
  selectingOnBoard?: boolean;
  combatSelection?: TableObjectSelection;
  seatObservation?: SeatAvatarObservation;
  boardMotion?: BoardMotion;
  preview?: boolean;
  arrivalStyle?: ArrivalStyle;
  perspective?: boolean;
  sceneEnabled?: boolean;
  motionEnabled?: boolean;
  inspect?: (ref: string, anchor: HTMLButtonElement, entered: boolean) => void;
  activate?: (row: CardPlacement, item?: SceneCard) => void;
  groupMana?: (row: CardPlacement) => readonly GroupManaAction[];
  spellTargets?: readonly string[];
  targetSeat?: (seat: string) => void;
}>;

type OpenGallery = { key: string; group?: BattlefieldGroupSelection; origin: Rect; anchor?: DOMRect; scope?: string };
type CapturedBoard = {
  pointerId: number; motion: BoardMotion; size: RectSize; compact: boolean; ultrawide: boolean;
  opponent?: string; handClearance: number; pages: Readonly<Record<string, number>>;
};
type RectSize = Pick<Rect, "width" | "height">;

class SceneBoundary extends Component<{ failure: () => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() { return { failed: true }; }
  componentDidCatch() { this.props.failure(); }
  render() { return this.state.failed ? null : this.props.children; }
}

function position(rect: Rect, origin: { x: number; y: number } = { x: 0, y: 0 }) {
  return { left: rect.x - origin.x, top: rect.y - origin.y, width: rect.width, height: rect.height };
}

export default function MeridianFrame({ seats, ownSeat, out, reconnectingSeats, watching = false, hand, hasHandEntries = Boolean(hand), handControls, rail, controls, stackFocus, choiceFocus, selectingOnBoard, combatSelection, seatObservation, boardMotion, preview, arrivalStyle = "neutral", perspective = true,
  sceneEnabled = true, motionEnabled = true, inspect, activate, groupMana, spellTargets, targetSeat }: Props) {
  const field = useRef<HTMLDivElement>(null);
  const display = useMeridianDisplay(field);
  const watchArea = useRef<HTMLDivElement>(null);
  const contactDriver = useRef<CombatContactDriver | null>(null);
  const anchors = useRef(new Map<string, HTMLButtonElement>());
  const gallery = useRef<HTMLDivElement>(null);
  const galleryLauncher = useRef<HTMLButtonElement>(null);
  const [measuredSize, setSize] = useState({ width: 0, height: 0 });
  const [capture, setCapture] = useState<CapturedBoard>();
  const captured = capture && capture.motion.scope === boardMotion?.scope && capture.motion.view === boardMotion.view
    ? capture : undefined;
  const size = captured?.size ?? measuredSize;
  const compact = captured?.compact ?? display.compact;
  const ultrawide = captured?.ultrawide ?? display.ultrawide;
  const [pages, setPages] = useState<Readonly<Record<string, number>>>({});
  const [failed, setFailed] = useState(false);
  const [sceneReady, setSceneReady] = useState(false);
  const [missingArtwork, setMissingArtwork] = useState<ReadonlySet<string>>(() => new Set());
  const [hovered, setHovered] = useState<string>();
  const [open, setOpen] = useState<OpenGallery>();
  const [tapped, setTapped] = useState<{ key: string; ref: string; motion: BoardMotion }>();
  const [traveling, setTraveling] = useState<ReadonlySet<string>>(() => new Set());
  const flatOnly = !sceneEnabled || failed || display.forcedColors;
  const scenePending = !flatOnly && !sceneReady;
  const flat = flatOnly || scenePending;
  const canRetryScene = sceneEnabled && failed && !display.forcedColors;
  const renderer = flat ? "flat" : "scene";
  const animatedMotion = motionEnabled ? boardMotion : undefined;
  const present = useSeatDepartures(watching ? watchArea : field, boardMotion, seats, ownSeat, renderer, motionEnabled);
  useLayoutEffect(() => {
    if (!flatOnly) return;
    setSceneReady(false);
    setMissingArtwork(current => current.size ? new Set() : current);
  }, [flatOnly]);
  const wasWatching = useRef(false);
  useLayoutEffect(() => {
    if (wasWatching.current === watching) return;
    wasWatching.current = watching;
    const root = field.current;
    if (!root || root.ownerDocument.activeElement !== root.ownerDocument.body) return;
    const target = watching && watchArea.current?.querySelector<HTMLSelectElement>(".spectator-board-view select");
    (target || root).focus({ preventScroll: true });
  }, [watching]);
  const overview = present.seats.filter(seat => !seat.retiring);
  const opponents = overview.filter(seat => seat.id !== present.local);
  const opponent = opponents.find(seat => seat.id === (captured?.opponent ?? display.opponent)) ?? opponents[0];
  const handClearance = captured?.handClearance ?? (compact && hasHandEntries ? 104 : 0);
  // Spectators already have a dedicated controls row. Keep the compact
  // pilot controls above the opponent's projected seat and connection label.
  const controlClearance = compact && !watching && controls ? 40 : 0;
  const visiblePages = captured?.pages ?? pages;
  const layout = useMemo(() => layoutBoard(size,
    compact ? present.seats.filter(seat => seat.id === present.local || seat.id === opponent?.id) : present.seats,
    present.local, visiblePages, perspective, ultrawide ? 2100 : undefined, handClearance, controlClearance),
  [size, present, visiblePages, perspective, compact, ultrawide, opponent?.id, handClearance, controlClearance]);
  const keyboard = useBattlefieldKeyboard(field, anchors, layout,
    (lane, page) => setPages(current => ({ ...current, [lane]: page })));

  useLayoutEffect(() => {
    if (!capture) return;
    if (!captured) {
      setCapture(undefined);
      return;
    }
    const owner = field.current?.ownerDocument.defaultView;
    if (!owner) return;
    function release(event: Event) {
      if (event instanceof PointerEvent && event.pointerId !== capture?.pointerId) return;
      setCapture(undefined);
    }
    function releaseIfButtonUp(event: PointerEvent) {
      if (event.buttons === 0) release(event);
    }
    owner.addEventListener("pointerup", release);
    owner.addEventListener("pointercancel", release);
    owner.addEventListener("pointermove", releaseIfButtonUp);
    owner.addEventListener("blur", release);
    return () => {
      owner.removeEventListener("pointerup", release);
      owner.removeEventListener("pointercancel", release);
      owner.removeEventListener("pointermove", releaseIfButtonUp);
      owner.removeEventListener("blur", release);
    };
  }, [capture, captured]);
  const tappedRow = display.panel === "viewer" && tapped && boardMotion && tapped.motion.scope === boardMotion.scope
    && tapped.motion.view === boardMotion.view
    ? layout.cards.find(row => row.key === tapped.key && row.card?.id === tapped.ref && placementHasAction(row)) : undefined;
  const arrivals = usePermanentArrivals(field, animatedMotion, layout, arrivalStyle,
    renderer, Boolean(preview || choiceFocus || combatSelection));
  const choiceHighlight = choiceFocus ? layout.cards.find(row => !row.zone && !row.relation && row.card?.id === choiceFocus) : undefined;
  const prints = useMatchBoardPrints(layout.cards.flatMap(({ card, partner }) =>
    [card?.id, partner?.id].filter((id): id is string => Boolean(id))));
  const usePrint = (card: SceneCard | undefined) => {
    const print = card && prints.get(card.id);
    return card && print ? { ...card, art: print.src, artKey: "approved:" + print.asset + ":" + (card.fallbackArt ?? "") } : card;
  };
  const printRow = (row: CardPlacement) => prints.size
    ? { ...row, card: usePrint(row.card), partner: usePrint(row.partner) } : row;
  const publicPrints = new Map(layout.cards.flatMap(row => {
    if (row.zone || row.relation || !row.card) return [];
    const members = row.stack?.length ? row.stack : [row.card];
    return members.flatMap(member => {
      const card = !member.faceDown ? usePrint(member) : undefined;
      return card?.art ? [[card.id, {
        src: card.art, slot: row.key, tapped: Boolean(card.tapped), mask: members.length === 1,
      }]] as const : [];
    });
  }));
  const focused = record(stackFocus);
  const trace = record(focused.trace);
  const sourceRef = record(trace.source).ref;
  const source = typeof sourceRef === "string" ? layout.cards.find(row => !row.zone && row.relation?.placement !== "under"
    && (row.card?.id === sourceRef || row.stack?.some(member => member.id === sourceRef))) : undefined;
  const sourceSeat = !source && trace.origin === "hand" && focused.kind === "spell"
    && typeof focused.ctl === "string" ? focused.ctl : undefined;
  const group = open?.group;
  const currentMembers = group && open.scope === boardMotion?.scope ? liveBattlefieldGroup(seats, group) : [];
  const groupHead = currentMembers[0];
  const visibleGroup = groupHead && layout.cards.find(row => !row.zone && !row.relation
    && row.seat === group?.seat && row.lane === group.lane && row.card?.id === groupHead.id);
  const selected = group ? (visibleGroup ?? {
    ...open.origin, key: groupHead?.id ?? open.key, seat: group.seat, lane: group.lane, card: groupHead, stack: currentMembers,
  }) : layout.cards.find(card => card.key === open?.key);
  const opened = selected && printRow(selected);
  const commandGallery = opened?.zone === "cmd";
  const members = commandGallery ? [opened.card, opened.partner].filter(Boolean) as SceneCard[] : opened?.stack;
  const galleryTitle = commandGallery ? "Command zone" : opened?.relation?.placement === "under"
    ? "Linked exile cards" : opened?.relation ? "Attached cards"
      : groupHead ? `${groupHead.name} ×${currentMembers.length}` : "Battlefield group";
  const groupAnchor = group && open.anchor;
  const unsupported = useCallback(() => { setSceneReady(false); setFailed(true); }, []);
  const startupPointer = useRef<number | null>(null);
  const firstSceneFrame = useRef(false);
  const ready = useCallback(() => {
    firstSceneFrame.current = true;
    if (startupPointer.current === null) setSceneReady(true);
  }, []);

  useLayoutEffect(() => {
    const owner = field.current?.ownerDocument.defaultView;
    if (!scenePending || !owner) return;
    let frame = 0;
    function release(event?: PointerEvent) {
      if (event && event.pointerId !== startupPointer.current) return;
      startupPointer.current = null;
      if (firstSceneFrame.current && !frame) frame = owner!.requestAnimationFrame(() => {
        frame = 0;
        if (startupPointer.current === null) setSceneReady(true);
      });
    }
    const blur = () => release();
    owner.addEventListener("pointerup", release);
    owner.addEventListener("pointercancel", release);
    owner.addEventListener("blur", blur);
    return () => {
      owner.removeEventListener("pointerup", release);
      owner.removeEventListener("pointercancel", release);
      owner.removeEventListener("blur", blur);
      owner.cancelAnimationFrame(frame);
      startupPointer.current = null;
      firstSceneFrame.current = false;
    };
  }, [scenePending]);
  const projectRect = (rect: Rect, height = guideHeight) => perspective
    ? perspectiveBounds(rect, size, height) : rect;

  function cardRect(row: CardPlacement) {
    const height = placementFace(row);
    const bounds = projectRect(row, height);
    if (!flatOnly || !perspective || !row.zone) return bounds;
    // Flat wells use the width at their centerline so neighboring buttons
    // follow the row's spacing instead of overlapping skewed bounding boxes.
    const y = row.y + row.height / 2;
    const left = perspectivePoint({ x: row.x, y }, size, height).x;
    const right = perspectivePoint({ x: row.x + row.width, y }, size, height).x;
    return { ...bounds, x: left, width: right - left };
  }

  useLayoutEffect(() => {
    const element = field.current;
    if (!element) return;
    function resize() {
      if (!element) return;
      const { clientWidth: width, clientHeight: height } = element;
      setSize(current => width === current.width && height === current.height ? current : { width, height });
    }
    const observer = new ResizeObserver(resize);
    observer.observe(element);
    resize();
    return () => observer.disconnect();
  }, []);

  useLayoutEffect(() => {
    const dialog = gallery.current;
    if (!open || !dialog) return;
    if (!dialog.matches(":popover-open")) dialog.showPopover();
    dialog.querySelector<HTMLElement>("button")?.focus({ preventScroll: true });
    const launcher = galleryLauncher.current;
    if (commandGallery && launcher) {
      const viewport = dialog.ownerDocument.defaultView!;
      const align = () => {
        const anchor = launcher.getBoundingClientRect();
        const panel = dialog.getBoundingClientRect();
        dialog.style.left = Math.max(8, Math.min(anchor.left, viewport.innerWidth - panel.width - 8)) + "px";
        dialog.style.top = Math.max(8, Math.min(anchor.top, viewport.innerHeight - panel.height - 8)) + "px";
      };
      align();
      const observer = new ResizeObserver(align);
      observer.observe(launcher);
      observer.observe(dialog);
      viewport.addEventListener("resize", align);
      return () => {
        observer.disconnect();
        viewport.removeEventListener("resize", align);
      };
    }
  }, [open, commandGallery]);

  function examine(row: CardPlacement, entered: boolean, anchor = anchors.current.get(row.key), member = row.card) {
    setHovered(current => entered ? row.key : current === row.key ? undefined : current);
    if (anchor && member) inspect?.(member.id, anchor, entered);
  }

  function choose(row: CardPlacement, anchor = anchors.current.get(row.key), touch = false) {
    if (row.zone === "cmd" || (row.stack?.length ?? 0) > 1) {
      if (row.card) {
        examine(row, false, anchor);
        galleryLauncher.current = anchor ?? null;
        const group = selectBattlefieldGroup(row);
        const { x, y, width, height } = row;
        setOpen({ key: row.key, group, origin: { x, y, width, height },
          anchor: group ? anchor?.getBoundingClientRect() : undefined, scope: boardMotion?.scope });
      }
      return;
    }
    if (compact && touch && rail && row.card && !row.zone && !selectingOnBoard) {
      setTapped(boardMotion ? { key: row.key, ref: row.card.id, motion: boardMotion } : undefined);
      examine(row, true, anchor);
      display.showPanel("viewer", anchor);
      return;
    }
    activate?.(row);
  }

  function close() {
    const origin = galleryLauncher.current;
    galleryLauncher.current = null;
    const launcher = group ? (visibleGroup && anchors.current.get(visibleGroup.key))
      : origin?.isConnected ? origin : open ? anchors.current.get(open.key) : undefined;
    (launcher ?? field.current)?.focus({ preventScroll: true });
    setOpen(undefined);
  }

  function cardAnchor(row: CardPlacement, style: CSSProperties, interactive = false) {
    const ref = row.card?.id;
    const combat = ref && combatSelection?.selected.includes(ref) ? "selected"
      : ref && combatSelection?.refs.includes(ref) ? "available" : undefined;
    return <SceneCardAnchor key={row.key} row={printRow(row)} style={style} flat={flat} missingArtwork={missingArtwork}
      tabIndex={keyboard.tabIndex(row.key)}
      interactive={interactive || compact} stackSource={source?.key === row.key} choiceHighlight={choiceHighlight?.key === row.key}
      traveling={ref !== undefined && traveling.has(ref)}
      combat={combat} examine={examine} choose={choose}
      register={node => {
        if (node) anchors.current.set(row.key, node); else anchors.current.delete(row.key);
      }} />;
  }

  const boardControls = (controls || flatOnly || Boolean(out?.length)) && <div className={styles.boardControls} data-fan-occluder
    onFocusCapture={watching && compact && display.panel ? display.closePanel : undefined}>
    {Boolean(out?.length) && <ul className={styles.outSeats} aria-label="Players out of the game">
      {out?.map(seat => <li key={seat.id} tabIndex={-1} data-out-seat={seat.id} title={seat.name}
        aria-label={seat.name === "Seat " + seat.id ? seat.name + ", out" : "Seat " + seat.id + ", " + seat.name + ", out"}>
        <b>{seat.id}</b><span>Out</span>
      </li>)}
    </ul>}
    {controls}
    {flatOnly && <span className={styles.boardMode} role="status">2D board</span>}
    {canRetryScene && <button className={styles.restore} type="button" onClick={() => setFailed(false)}>Retry 3D board</button>}
  </div>;

  const battlefield = (
    <div ref={field} id="meridian-battlefield" tabIndex={-1} role="region" aria-label="Meridian battlefield"
      className={styles.field} data-testid="meridian-field" data-field-renderer={flat ? "dom" : "webgl"} data-field-camera={perspective ? "perspective" : "orthographic"}
      data-board-captured={Boolean(captured) || undefined}
      onFocusCapture={keyboard.onFocus} onKeyDown={keyboard.onKeyDown}
      onPointerDownCapture={event => {
        if (scenePending && event.isPrimary) startupPointer.current = event.pointerId;
      }}>
      <div className={styles.canvas} data-scene-loading={scenePending || undefined}
        style={captured ? { width: size.width, height: size.height } : undefined}>
        {!flatOnly && layout.seats.length > 0 && <SceneBoundary failure={unsupported}>
          <Suspense fallback={null}>
            <BoardCanvas size={size} layout={prints.size ? { ...layout, cards: layout.cards.map(printRow) } : layout}
              highlighted={hovered ?? choiceHighlight?.key} stackSource={source?.key} sourceSeat={sourceSeat}
              combatSelection={combatSelection} inspect={(row, entered, member) => examine(row, entered, undefined, member)}
              activate={choose} perspective={perspective} unavailable={unsupported} ready={ready}
              onArtworkFailures={setMissingArtwork}
              contactDriver={contactDriver} seatObservation={motionEnabled ? seatObservation : undefined}
              boardMotion={animatedMotion} traveling={motionEnabled ? traveling : undefined}
              arrivals={arrivals} arrivalStyle={import.meta.env.VITE_TABLETOP_ARRIVALS_ENABLED === "0" ? "neutral" : arrivalStyle} />
          </Suspense>
        </SceneBoundary>}
      </div>
      {!watching && boardControls}
      {ownSeat && <svg className={styles.dropRegion} aria-hidden="true" viewBox={`0 0 ${size.width} ${size.height}`}>
        <polygon data-hand-drop-region="" points={dropOutline(layout, size, perspective)} />
      </svg>}
      {flat && <svg className={styles.guides} aria-hidden="true" viewBox={`0 0 ${size.width} ${size.height}`}>
        {layout.guides.map((guide, index) => {
          const from = perspective ? perspectivePoint(guide.from, size, guideHeight) : guide.from;
          const to = perspective ? perspectivePoint(guide.to, size, guideHeight) : guide.to;
          return <line key={index} x1={from.x} y1={from.y} x2={to.x} y2={to.y}
            stroke={guide.tone === "brass" ? "#edc88b" : "#a2b9bd"} strokeOpacity=".36" />;
        })}
      </svg>}
      {layout.seats.map(({ seat, avatar, header, local, zoneDock, ...rect }) => {
        const visibleAvatar = projectRect(avatar, 2);
        const visibleHeader = projectRect(header);
        const targetable = combatSelection?.refs.includes(seat.id) === true;
        const spellTarget = spellTargets?.includes(seat.id);
        const avatarCenter = visibleAvatar.y + visibleAvatar.height / 2;
        const headerCenter = visibleHeader.y + visibleHeader.height / 2;
        const hitArea = {
          "--seat-target-left": Math.max(0, visibleHeader.x - visibleAvatar.x) + "px",
          minHeight: visibleAvatar.height + 2 * Math.abs(avatarCenter - headerCenter),
        } as CSSProperties;
        const portrait = Math.max(0, ["A", "B", "C", "D"].indexOf(seat.id));
        if (seat.retiring) return <div className={styles.retiringSeat} key={seat.id}
          style={position(rect)} aria-hidden="true" data-retiring-seat={seat.id}>
          {flat && <span className={styles.portrait}
            style={{ ...position(visibleAvatar, rect), backgroundImage: `url(${portraits})`,
              backgroundPosition: `${portrait * 100 / 3}% center` }} />}
          <strong style={{ left: visibleAvatar.x - rect.x, top: visibleAvatar.y + visibleAvatar.height - rect.y - 4,
            width: visibleAvatar.width }}>Out</strong>
        </div>;
        const label = [`Seat ${seat.id}, ${seat.name}, ${seat.life} life, ${seat.hand} in hand`,
          seat.active ? "Active turn" : "", seat.priority ? "Priority" : "", targetable ? "Eligible combat target" : spellTarget ? "Eligible target" : ""]
          .filter(Boolean).join(", ");
        const permanentCount = Object.values(seat.lanes).reduce((sum, lane) => sum + lane.length, 0);
        const seatKey = boardSeatKey(seat.id);
        const wells = keyboard.cardsByGroup.get(boardWellsKey(seat.id));
        return <section className={styles.seat} key={seat.id} style={{ ...position(rect), "--seat": seat.accent } as CSSProperties}
          data-seat={seat.id} data-local-seat={local || undefined} aria-label={"Seat " + seat.id + ", " + seat.name} data-testid={"player-" + seat.id}>
          <div className={styles.header} style={position(visibleHeader, rect)}>
            <button className={styles.seatName} type="button" onClick={() => targetSeat?.(seat.id)} style={hitArea}
              data-board-nav-key={seatKey} tabIndex={keyboard.tabIndex(seatKey)}
              ref={node => { if (node) anchors.current.set(seatKey, node); else anchors.current.delete(seatKey); }}
              aria-label={label} aria-description={seat.counterSummary || undefined}
              data-seat-target={seat.id} data-spell-target={spellTarget || undefined} data-combat-choice={targetable ? "available" : undefined}>
              <span aria-hidden="true" className={styles.avatarTarget} data-meridian-avatar={seat.id} data-fan-occluder
                title={seat.counterSummary || undefined} style={position(visibleAvatar, visibleHeader)}>
                {flat && <span className={styles.portrait} data-avatar-portrait={seat.id}
                  style={{ backgroundImage: `url(${portraits})`, backgroundPosition: `${portrait * 100 / 3}% center` }} />}
              </span>
              <span className={styles.plinth} data-meridian-plinth data-player-ref={seat.id}
                data-stack-source={sourceSeat === seat.id || undefined} style={{
                left: visibleAvatar.x - visibleHeader.x, top: visibleAvatar.y + visibleAvatar.height - visibleHeader.y - 4, width: visibleAvatar.width,
              }}>
                <strong aria-label={`${seat.life} life`}>{seat.life}</strong>
                <small aria-label={`${seat.hand} cards in hand`}>{seat.hand} in hand</small>
              </span>
              <span className={styles.seatLetter}>{seat.id}</span>
              <strong>{seat.name}</strong>
              {seat.priority && <small>◆ Priority</small>}
              {!seat.priority && seat.active && <small>Active turn</small>}
            </button>
            {seat.id !== ownSeat && !preview && <small className={styles.seatConnection} role="status"
              aria-label={"Seat " + seat.id + " connection"}>{reconnectingSeats?.includes(seat.id) ? "Reconnecting" : null}</small>}
            <CommanderDamage seat={seat.id} value={(seat.damage ?? []).map(entry =>
              ({ cid: entry.ref, owner: entry.seat, n: entry.name, amount: entry.amount }))} />
          </div>
          <span aria-hidden="true" className={styles.faceSocket} data-meridian-face={seat.id}
            style={{ left: visibleAvatar.x - rect.x + visibleAvatar.width / 2,
              top: visibleAvatar.y - rect.y + visibleAvatar.height * .42 }} />
          <div className={styles.battlefield} data-testid={local ? "own-battlefield" : "battlefield-" + seat.id}
            data-own-battlefield={local && Boolean(ownSeat) || undefined} data-permanent-count={permanentCount}>
            {layout.lanes.filter(lane => lane.seat === seat.id).map(lane => {
              const caption = projectRect({ ...lane, height: laneLabelHeight(local, lane.width) });
              return <div className={styles.lane} key={lane.key} style={position(caption, rect)} aria-label={lane.label} role="group"
                data-narrow-lane={!local && lane.width < narrowLaneWidth || undefined}>
                <header><span>{!local && lane.label === "Other permanents" ? "Other" : !local && lane.label === "Planeswalkers" ? "Walkers" : lane.label}</span>{lane.pages > 1 && <div className={styles.lanePager} data-fan-occluder>
                  <button type="button" aria-label={"Previous " + lane.label + " page"} disabled={lane.current <= 0}
                    onClick={() => setPages(current => ({ ...current, [lane.key]: lane.current - 1 }))}>‹</button>
                  <span>{lane.current + 1}/{lane.pages}</span>
                  <button type="button" aria-label={"Next " + lane.label + " page"} disabled={lane.current + 1 >= lane.pages}
                    onClick={() => setPages(current => ({ ...current, [lane.key]: lane.current + 1 }))}>›</button>
                </div>}</header>
                {keyboard.cardsByGroup.get(lane.key)?.map(row => cardAnchor(row, position(cardRect(row), caption)))}
              </div>;
            })}
            {!zoneDock && wells && <div className={styles.localZones} role="group" aria-label={"Seat " + seat.id + " zones"}>
              {wells.map(row => cardAnchor(row, position(cardRect(row), rect)))}
            </div>}
            {zoneDock && <OpponentZones dock={zoneDock} seat={seat.id} origin={rect} project={projectRect}
              renderCard={(row, style) => cardAnchor(row, style, true)} />}
          </div>
        </section>;
      })}
      {!preview && <ArrivalOverlay active={arrivals} project={cardRect} />}
      {combatHitCuesEnabled && boardMotion && <CueLayer key={boardMotion.scope} view={boardMotion.view}
        driver={contactDriver} motionEnabled={motionEnabled} />}
      {hand && <div className={styles.hand} data-reserve-hand-controls={Boolean(handControls) || undefined}>{hand}</div>}
      {handControls && <div className={styles.handControls} data-fan-occluder>{handControls}</div>}
      {!preview && motionEnabled && <ZoneMotionLayer motion={animatedMotion} ownSeat={ownSeat}
        renderer={renderer} prints={publicPrints} onLands={setTraveling} />}
      {!preview && <OutcomeMotionLayer motion={boardMotion} renderer={renderer} layout={layout} motionEnabled={motionEnabled} />}
      {opened && members && <div ref={gallery} className={styles.gallery} data-fan-occluder
        popover="auto" role="dialog" aria-label={galleryTitle}
        data-command-gallery={commandGallery || undefined}
        data-battlefield-group={Boolean(group) || undefined}
        style={groupAnchor ? {
          left: Math.max(9, Math.min(groupAnchor.right + 9, window.innerWidth - 349)),
          top: Math.max(9, Math.min(groupAnchor.top - 26, window.innerHeight - 235)),
        } : undefined}
        onToggle={event => { if (event.newState === "closed") close(); }}>
        <header><strong>{galleryTitle}</strong>
          <button type="button" onClick={() => gallery.current?.hidePopover()}>Close</button></header>
        {group ? <MeridianBattlefieldGroup key={open.key} row={opened} mana={groupMana?.(opened) ?? []}
          inspect={inspect} activate={activate} close={() => gallery.current?.hidePopover()} /> : <div>
          {members.map((card, index) => <button type="button" aria-label={card.name} key={card.id}
            data-playable={card.playable || undefined} aria-description={card.playable ? "Action available" : undefined}
            onFocus={event => inspect?.(card.id, event.currentTarget, true)}
            onBlur={event => inspect?.(card.id, event.currentTarget, false)}
            onMouseEnter={event => inspect?.(card.id, event.currentTarget, true)}
            onMouseLeave={event => inspect?.(card.id, event.currentTarget, false)}
            onClick={() => { gallery.current?.hidePopover(); activate?.(opened, card); }}>
            {commandGallery && opened.taxes?.[index] !== undefined && <small className={styles.commandTax}>Commander tax +{opened.taxes[index]}</small>}
            {card.art && <img src={card.art} alt="" draggable={false} />}
            {card.name}
          </button>)}
        </div>}
      </div>}
    </div>
  );

  return <div className={styles.frame} data-meridian-frame={preview ? "preview" : "live"}
    data-compact-table={compact || undefined} data-compact-hand={handClearance || undefined}
    data-wide-table={ultrawide || undefined}
    onKeyDown={display.closeOnEscape} onFocusCapture={display.closeOnBoardFocus}
    onGotPointerCapture={event => {
      if (!captured && boardMotion && event.target instanceof Element && event.target.closest("[data-fan-entry]")) {
        setCapture({ pointerId: event.pointerId, motion: boardMotion, size, compact, ultrawide,
          opponent: opponent?.id, handClearance, pages });
      }
    }}
    onLostPointerCapture={event => { if (event.pointerId === captured?.pointerId) setCapture(undefined); }}>
    {compact && <CompactTableControls seats={overview} out={out} local={present.local}
      opponent={opponent?.id} panel={display.panel} onPanel={rail ? display.togglePanel : undefined}
      onHand={hasHandEntries ? () => {
        display.closePanel();
        field.current?.querySelector<HTMLButtonElement>("[data-fan-entry]")?.focus();
      } : undefined}
      onSeat={seat => {
        if (seat === present.local) field.current?.focus();
        else display.setOpponent(seat);
      }} />}
    <div ref={watchArea} className={styles.fieldArea} data-watching={watching || undefined}
      tabIndex={watching ? -1 : undefined} role={watching ? "group" : undefined} aria-label={watching ? "Spectator board" : undefined}>
      {watching && boardControls}
      {battlefield}
    </div>
    {rail && <aside ref={display.panelRef} id="meridian-table-panel" tabIndex={-1} className={styles.rail}
      data-meridian-rail data-meridian-sheet={compact ? display.panel : undefined}
      hidden={compact && !display.panel}
      aria-label={compact && display.panel === "viewer" ? "Card viewer panel"
        : display.panel === "zones" ? "Zones panel"
          : compact ? "Activity and stack panel" : "Card viewer, stack and activity"} data-fan-occluder>
      {tappedRow?.card && <button type="button" className={styles.touchAction} onClick={() => {
        display.closePanel();
        setTapped(undefined);
        activate?.(tappedRow);
      }}>Use {tappedRow.card.name}</button>}
      {rail}
      {compact && display.panel === "zones" && <CompactZones rows={layout.cards.filter(row => row.zone)}
        onZone={(row, anchor) => { display.closePanel(); choose(row, anchor); }} />}
    </aside>}
    {rail && motionEnabled && <StackMotionLayer motion={animatedMotion} renderer={renderer} />}
  </div>;
}
