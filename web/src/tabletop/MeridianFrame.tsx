import { lazy, Suspense, useCallback, useContext, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { ProjectedFocus } from "./scene/ProjectedFocus";
import { OpeningTable } from "../gameSession/TableOpening";
import { list,record } from "../choices";
import { usePrintContinuity } from "./motion/usePrintContinuity";
import { useMatchBoardPrints, type BoardPrint } from "../MatchArtwork";
import type { JsonValue } from "../generated/protocol";
import { withEnteringCreatures } from "./EnteringAttackers";
import { useCombatDrag, type CombatGuide } from "./MeridianCombat";
import type { TableObjectSelection } from "../PublicActionDraft";
import { CompactStack, type StackOverview } from "./CompactStack";
import { CompactTableControls, CompactZones, useMeridianDisplay } from "./CompactTableControls";
import { SceneCardAnchor } from "./SceneCardAnchor";
import { liveBattlefieldGroup, selectBattlefieldGroup } from "./battlefieldGroup.ts";
import { combatHitCuesEnabled } from "./renderingOptions";
import { choiceOpponent, type ChoiceNavigation, type LaneBrowse } from "./scene/choiceNavigation";
import { MeridianBattlefieldGroup, type GroupManaAction } from "./MeridianBattlefieldGroup";
import MeridianFinale from "./MeridianFinale";
import { applyVolleySeatPreview, SceneBoundary, YourTurn, type CapturedBoard, type OpenGallery } from "./meridianFrameParts";
import { boardWellsKey, MeridianSeatSection } from "./meridianFrameSeat";
import { useHitReadout } from "./motion/useHitReadout";
import type { useLoopPlayback } from "../useLoopPlayback";
import { useSeatReflow } from "./useSeatReflow";
import { useTapLabels } from "./motion/useTapLabels";
import { useAttachmentPeek } from "./scene/useAttachmentPeek";
import { AttachmentCards, AttachmentFan, useAttachmentFan } from "./AttachmentFan";
import { useRemovalLayout } from "./motion/useRemovalLayout";
import { meridianCardBackImage } from "./cardBack";
import { useMeridianAudio } from "./audio/useMeridianAudio";
import type { CombatMotion } from "./renderingOptions";
import type { Loadout } from "./motion/effectLibrary";
import { worlds, type World } from "./scene/worlds";
import type { SeatAvatarObservation } from "./motion/seatAvatarMotion";
import CueLayer from "./motion/CueLayer";
import { StackMotionLayer } from "./motion/StackMotionLayer";
import { TerrainBridge } from "./scene/TerrainBridge";
import { ZoneMotionLayer } from "./motion/ZoneMotionLayer";
import { ArrivalOverlay } from "./motion/ArrivalOverlay";
import { usePermanentArrivals } from "./motion/usePermanentArrivals";
import type { ArrivalStyle } from "./arrivalAppearance";
import { LibraryShuffleLayer } from "./motion/LibraryShuffleLayer";
import { OutcomeMotionLayer } from "./motion/OutcomeMotionLayer";
import { useSeatDepartures } from "./useSeatDepartures";
import { useBattlefieldKeyboard } from "./useBattlefieldKeyboard";
import type { OutSeat } from "./seatDeparture";
import type { BoardMotion } from "./motion/planCues";
import type { CombatContactDriver } from "./scene/CombatContacts";
import { evolves, sleevesFor, type Sleeve, type SleeveStyle } from "./sleeveArt";
import { useLibraryHistory } from "./LibraryWitness";
import { dropOutline } from "./handDrop";
import {crossTable} from "./scene/atlas/livingPlacement";
import { guideHeight, layoutBoard, mapPlayWidth, layoutPlayerBoard, layoutWatchBoard, perspectiveBounds, perspectivePoint, placementFace, type CardPlacement, type Rect, type SceneCard, type SceneSeat } from "./scene/boardLayout";
import styles from "./meridianFrame.module.css";
import "./boardGallery.css";
import "./desktopScale.css";
import "./compactPayment.css";
import atmosphere from "./atmosphere.module.css";

const BoardCanvas = lazy(() => import("./scene/BoardCanvas"));

type Props = Readonly<{
  finished?: boolean;
  finalScenery?: boolean;
  seats: readonly SceneSeat[];
  playback?: ReturnType<typeof useLoopPlayback>;
  ownSeat: string;
  out?: readonly OutSeat[];
  openingSeats?: readonly string[];
  reconnectingSeats?: readonly string[];
  watching?: boolean;
  watchFocus?: { seat: string; follow: (seat: string) => void };
  sleeve?: Sleeve;
  botSleeves?: Record<string, SleeveStyle>;
  world?: World;
  effects?: Loadout;
  hand?: ReactNode;
  hasHandEntries?: boolean;
  handControls?: ReactNode;
  rail?: ReactNode;
  controls?: ReactNode;
  compactStack?: StackOverview;
  stackFocus?: JsonValue;
  inspectSpell?: (id: string) => void;
  choiceFocus?: string;
  selectingOnBoard?: boolean;
  choiceStep?: string;
  choiceSource?: string;
  fieldAbility?: boolean;
  combatSelection?: TableObjectSelection;
  combatGuide?: CombatGuide;
  seatObservation?: SeatAvatarObservation;
  boardMotion?: BoardMotion;
  preview?: boolean;
  arrivalStyle?: ArrivalStyle;
  perspective?: boolean;
  sceneEnabled?: boolean;
  motionEnabled?: boolean;
  combatMotion?: CombatMotion;
  inspect?: (ref: string, anchor: HTMLButtonElement, entered: boolean) => void;
  directMana?: (ref: string) => boolean;
  activate?: (row: CardPlacement, item?: SceneCard, singleClick?: boolean) => void;
  groupMana?: (row: CardPlacement) => readonly GroupManaAction[];
  onKnownHand?: (seat: string) => void;
  spellTargets?: readonly string[];
  cardTargets?: readonly string[];
  payment?: { eligible: readonly string[]; selected: readonly string[] };
  targetSeat?: (seat: string) => void;
  openEmotes?: (anchor: HTMLElement) => void;
}>;

export default function MeridianFrame({ finished, seats: currentSeats, playback, ownSeat, out, openingSeats, reconnectingSeats, watching = false, watchFocus, hand, hasHandEntries = Boolean(hand), handControls, rail, controls, compactStack, stackFocus, inspectSpell, choiceFocus, selectingOnBoard, choiceStep, choiceSource, fieldAbility, combatSelection, combatGuide, seatObservation, boardMotion, preview, arrivalStyle = "neutral", perspective = true,
  finalScenery, directMana, sceneEnabled = true, motionEnabled: allowMotion = true, combatMotion="impact", inspect, activate, groupMana, spellTargets, cardTargets, payment, targetSeat, openEmotes, sleeve, botSleeves, onKnownHand, world, effects }: Props) {
  // Keep the previously visible battlefield while an approved prefix is
  // being shown. Never bridge a reconnect, principal or timeline change.
  const before = useRef<{ scope: string; rows: readonly SceneSeat[] } | null>(null);
  const volley = playback?.volley;
  useLayoutEffect(() => {
    if (!boardMotion || preview) before.current = null;
    else if (!volley) before.current = { scope: boardMotion.scope, rows: currentSeats };
  }, [currentSeats, boardMotion, preview, volley]);
  const seats = applyVolleySeatPreview(currentSeats, before.current, boardMotion, playback);
  const target = volley && playback ? volley.hits[Math.max(0, playback.played - 1)]?.seat : undefined;
  const field = useRef<HTMLDivElement>(null);
  const display = useMeridianDisplay(field);
  // Withdraw active cues together when motion is disabled. A stalled
  // demand frame must not leave a partial pose waiting to resume later.
  const motionEnabled = allowMotion && !display.reducedMotion;
  const watchArea = useRef<HTMLDivElement>(null);
  const seatIds = seats.map(seat => seat.id).join("");
  const sleeves = useMemo(() => sleevesFor(seatIds, watching ? "" : ownSeat,
    sleeve, botSleeves), [seatIds, ownSeat, watching, sleeve, botSleeves]);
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
  const pair = captured?.pair ?? (compact && !watching && display.landscape);
  const ultrawide = captured?.ultrawide ?? display.ultrawide;
  const [pages, setPages] = useState<Readonly<Record<string, number>>>({});
  const [failed, setFailed] = useState(false);
  const [sceneReady, setSceneReady] = useState(false);
  const [missingArtwork, setMissingArtwork] = useState<ReadonlySet<string>>(() => new Set());
  const [hovered, setHovered] = useState<string>();
  const [open, setOpen] = useState<OpenGallery>();

  const [zoneFlights, setZoneFlights] = useState<ReadonlySet<string>>(() => new Set());
  const [traveling, setTraveling] = useState<ReadonlySet<string>>(() => new Set());
  const flatOnly = !sceneEnabled || failed || display.forcedColors;
  const opening = useContext(OpeningTable);
  const scenePending = !flatOnly && !sceneReady;
  const flat = flatOnly || scenePending;
  const canRetryScene = sceneEnabled && failed && !display.forcedColors;
  const renderer = flat ? "flat" : "scene";
  const animatedMotion = motionEnabled ? boardMotion : undefined;
  const libraries = useLibraryHistory(preview ? undefined : boardMotion);
  useHitReadout(field,flat || preview ? undefined : animatedMotion);
  const present = useSeatDepartures(watching ? watchArea : field, boardMotion, seats, ownSeat, motionEnabled);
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
  // Browsing during a draft is temporary. Cancel, submit or a change of
  // decision restores the user's table without mutating their saved pages.
  const step = watching || volley || captured ? undefined : choiceStep;
  const [browse, setBrowse] = useState<{step: string; seat?: string; pages?: LaneBrowse}>();
  const manual = step && step === browse?.step ? browse : undefined;
  useLayoutEffect(() => {
    if (browse && browse.step !== step) setBrowse(undefined);
  }, [step, browse]);
  const navigation = useMemo<ChoiceNavigation | undefined>(() => step ? {
    eligible: new Set(combatGuide?.visible ?? spellTargets),
    selected: new Set(combatGuide?.assigned ?? [...(cardTargets ?? []), ...(payment?.selected ?? [])]),
    focus: combatGuide && new Set(combatGuide.focus),
    combat: combatGuide?.kind,
    pages: manual?.pages, payment: Boolean(payment?.eligible.length), source: choiceSource,
  } : undefined, [step, spellTargets, cardTargets, payment, choiceSource, combatGuide, manual]);
  function setPage(lane: string, page: number) {
    if (step) setBrowse({ ...manual, step, pages: { ...manual?.pages, [lane]: page } });
    else setPages(current => ({ ...current, [lane]: page }));
  }
  function pickOpponent(seat: string) {
    if (step) setBrowse({ ...manual, step, seat });
    else display.setOpponent(seat);
  }
  const selectedOpponent = captured?.opponent ?? display.opponent;
  const preferred = opponents.find(seat => seat.id === selectedOpponent)
    ?? opponents.find(seat => seat.active) ?? opponents[0];
  const opponent = compact ? choiceOpponent(opponents, preferred, navigation, manual?.seat) : preferred;
  // Keep the hand gutter constant across stack changes. Larger tablet
  // cards rise farther into the field, including their mana symbols.
  // Preserve a seat header and two rows of zone cards when coaching or
  // a high browser toolbar shortens a landscape board.
  const reserve = pair ? Math.min(Math.max(50, size.height - 113), 110, Math.max(94, Math.round(size.height * .28)))
    : size.width < 600 ? Math.min(112,Math.max(82,Math.floor(size.height*.218))) : Math.min(174, Math.max(138, Math.ceil(window.innerHeight * .084) + 73));
  // In short portrait views a permanent's menu can use the idle hand
  // space. Keep the fan mounted for the Hand shortcut and keyboard focus.
  // Decide from the viewport, not the remaining space after fitting the
  // menu. The menu's own height changes when the hand is tucked.
  const enteringAttackers = combatGuide?.entering;
  const tucked = compact && !pair && !watching && (fieldAbility || combatGuide) && window.innerHeight <= 680;
  const [peeking, setPeeking] = useState(false);
  const showingHand = Boolean(tucked && peeking && hasHandEntries);
  useLayoutEffect(() => { setPeeking(false); }, [step, tucked, hasHandEntries]);
  function returnToBoard() {
    setPeeking(false);
    field.current?.focus({ preventScroll: true });
  }
  const ribbonHeight = compactStack && !watching && !pair ? 48 : 0;
  const handClearance = captured?.handClearance ?? (compact
    ? hasHandEntries && !tucked ? reserve : ribbonHeight
    : 0);
  const visiblePages = captured?.pages ?? pages;
  const followed = watchFocus?.seat;
  const grid = watching && compact && !followed && present.seats.length > 1;
  const packedLayout = useMemo(() => {
    if (grid) return layoutWatchBoard(size, present.seats, visiblePages, perspective, handClearance);
    const shown = watching ? followed ? present.seats.filter(seat => seat.id === followed) : present.seats
      : compact ? present.seats.filter(seat => seat.id === present.local || seat.id === opponent?.id) : present.seats;
    // Only the local presentation turns while declaring attackers. The
    // engine still owns the tap and no mutation reaches the projected view.
    const attackers = !watching && combatGuide?.kind === "attack" && combatSelection?.selected;
    const visible = enteringAttackers ? withEnteringCreatures(shown, present.local, enteringAttackers)
      : attackers && attackers.length ? shown.map(seat => seat.id !== present.local ? seat : {
      ...seat, lanes: { ...seat.lanes, creatures: seat.lanes.creatures.map(card =>
        attackers.includes(card.id) && !card.tapped && !card.abilities?.some(a => a.keyword === "vigilance")
          ? { ...card, tapped: true, attackPreview: true } : card) },
    }) : shown;
    if (compact && !watching) return layoutPlayerBoard(size, visible, present.local, visiblePages, perspective, handClearance, pair, navigation);
    return layoutBoard(size, visible, present.local, visiblePages, perspective, mapPlayWidth(size,ultrawide,!!world&&!flat),
      handClearance, 0, navigation, !!world && crossTable(world) && !flat);
  }, [world, flat, size, present, visiblePages, navigation, perspective, compact, ultrawide, opponent?.id, handClearance, pair, watching, followed, grid, combatGuide?.kind, combatSelection?.selected, enteringAttackers]);
  // Reserve slots in the normal lane but exclude pending choices from
  // permanent counts, animation history, WebGL picking and match art requests.
  const settledLayout = useMemo(() => enteringAttackers ? {
    ...packedLayout, cards: packedLayout.cards.filter(row => !row.card?.pendingAttack),
    seats: packedLayout.seats.map(row => row.seat.id === present.local
      ? { ...row, seat: { ...row.seat, lanes: { ...row.seat.lanes,
        creatures: row.seat.lanes.creatures.filter(c => !c.pendingAttack) } } } : row),
  } : packedLayout, [packedLayout, enteringAttackers, present.local]);
  const survivors = useSeatReflow(settledLayout,animatedMotion,size,!flat && !captured && !preview && !compact);
  const { layout: stableLayout, spawning, landed } = useRemovalLayout(survivors, animatedMotion, !flat && !captured && !preview, field, perspective);
  const hiddenFlights = spawning.size ? new Set([...zoneFlights, ...survivors.cards.flatMap(row =>
    row.card && (spawning.get(row.key) ?? 1) * row.width < 6 ? [row.card.id] : [])]) : zoneFlights;
  const spread = useAttachmentFan(stableLayout, hovered, field, !compact && !open && !preview && !captured && !scenePending);
  const layout = useAttachmentPeek(stableLayout, field, spread.active?.key ?? hovered, choiceFocus, cardTargets, motionEnabled && !captured);
  const pile = spread.active && layout.cards.find(row => row.key === spread.active!.key);
  const attachedTo = pile && layout.cards.find(row => row.key === pile.relation?.host);
  useTapLabels(anchors.current, flat || preview ? undefined : animatedMotion, layout, size, perspective);
  useMeridianAudio({ field, board: preview ? undefined : boardMotion, observation: seatObservation, world, effects,
    volley: motionEnabled ? volley : undefined,
    layout, width: size.width, motionEnabled, animated: motionEnabled && !flat, contacts: combatMotion !== "amount" });
  const keyboard = useBattlefieldKeyboard(field, anchors, enteringAttackers ? packedLayout : layout, setPage, navigation?.eligible);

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
  const choiceHighlight = choiceFocus ? layout.cards.find(row => !row.zone && !row.relation && row.card?.id === choiceFocus) : undefined;
  // Match artwork is authorized per visible reference, including the new
  // stack reference of a spell. Never infer a face from a deck list.
  const stackRefs=list(boardMotion?.view.state.stack).slice(0,3).map(s=>record(s).id);
  const privateRefs=boardMotion?.view.principal==="pilot:"+ownSeat
    ?list(record(record(boardMotion.view.state.players)[ownSeat]).hand).slice(0,14).map(c=>record(c).id):[];
  const selectedPrints = useMatchBoardPrints([...stackRefs,...layout.cards.flatMap(({card,partner,stack})=>
    [card?.id,partner?.id,...(stack?.map(member => member.id) ?? [])]),...privateRefs,
    ...(boardMotion?.view.events.flatMap(event => {
      const draw = record(event.motion);
      return draw.kind === "draw" && event.a === ownSeat ? [draw.ref] : [];
    }) ?? [])]
    .filter((id): id is string => typeof id==="string"));
  const currentPrints = usePrintContinuity(selectedPrints, boardMotion);
  // The arrival observer also supplies the still, accessible entry count
  // when the OS requests reduced motion. Only its moving meshes opt out.
  const arrivals = usePermanentArrivals(field, allowMotion ? boardMotion : undefined, survivors, arrivalStyle,
    renderer, Boolean(preview || choiceFocus || combatSelection), currentPrints, spawning, landed);
  // Terminal state can retire the losing boards before playback. Reuse
  // only previously visible public slabs in the same stream and perspective.
  const priorPrints = useRef<{ scope: string; edition: string; art: Map<string, BoardPrint> } | null>(null);
  useLayoutEffect(() => {
    if (preview || !boardMotion) priorPrints.current = null;
    else if (!volley) {
      const art = new Map<string, BoardPrint>();
      for (const row of layout.cards) {
        if (row.zone === "lib" || row.relation) continue;
        for (const card of [row.card, row.partner]) {
          if (!card || card.faceDown) continue;
          const print = currentPrints.get(card.id);
          if (print && !print.pending) art.set(card.id, print);
        }
      }
      priorPrints.current = { scope: boardMotion.scope, edition: selectedPrints.playbackEdition, art };
    }
  }, [boardMotion, currentPrints, layout, preview, volley, selectedPrints.playbackEdition]);
  const saved = priorPrints.current;
  const prints = volley && saved && saved.scope === boardMotion?.scope && saved.edition === selectedPrints.playbackEdition
    ? new Map([...saved.art, ...currentPrints]) : currentPrints;
  const usePrint = (card: SceneCard | undefined) => {
    const print = card && !card.faceDown && prints.get(card.pendingAttack?.copyOf ?? card.id);
    // A denied reference has no usable face. Keep its public name and
    // controls available while the newer projection is on the way.
    if (card && print && print.pending && print.withheld) {
      return { ...card, art: undefined, fallbackArt: undefined, artKey: "withheld-print" };
    }
    return card && print ? { ...card, art: print.src, fallbackArt: undefined,
      artKey: print.pending ? "waiting-for-print" : "approved:" + print.asset } : card;
  };
  const printRow = (row: CardPlacement) => prints.size
    ? { ...row, card: usePrint(row.card), partner: usePrint(row.partner) } : row;
  const publicPrints = new Map(layout.cards.flatMap(row => {
    if ((row.zone && row.zone !== "gy" && row.zone !== "ex" && row.zone !== "cmd") || row.relation?.placement === "under" || !row.card) return [];
    const members = row.stack?.length ? row.stack : [row.card];
    return members.flatMap(member => {
      const card = !member.faceDown ? usePrint(member) : undefined;
      return card?.art ? [[card.id, {
        src: card.art, slot: row.key, tapped: Boolean(card.tapped), landscape: Boolean(card.landscape), mask: members.length === 1,
        attachment: row.relation?.placement === "side",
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
  const equipment = opened?.relation?.placement === "side";
  const printsFor = (cards: readonly SceneCard[]) => cards.map(card => usePrint(card) ?? card);
  const members = commandGallery ? [opened.card, opened.partner].filter(Boolean) as SceneCard[] : opened?.stack;
  const galleryTitle = commandGallery ? "Command zone" : opened?.relation?.placement === "under"
    ? "Linked exile cards" : equipment ? "Attached to " + opened.relation.hostName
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

  const lastTap = useRef<{key:string; view?: BoardMotion["view"]} | undefined>(undefined);
  const manaTouch = useRef<{ key: string; id: string; view: BoardMotion["view"]; at: number } | undefined>(undefined);
  function choose(row: CardPlacement, anchor = anchors.current.get(row.key), touch = false, detail = 0) {
    if (row.card?.pendingAttack) {
      enteringAttackers?.choose(row.card.pendingAttack.number - 1);
      return;
    }
    const previousTouch = manaTouch.current;
    manaTouch.current = undefined;
    const repeated = detail === 2 && lastTap.current?.key === row.key && lastTap.current.view === boardMotion?.view;
    lastTap.current = detail === 1 ? {key:row.key, view:boardMotion?.view} : undefined;
    if (row.relation && navigation && row.stack) {
      const eligible = row.stack.filter(member => navigation.eligible.has(member.id));
      if (eligible.length === 1) {
        activate?.(row, eligible[0]);
        return;
      }
    }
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
    if (compact && rail && row.card && !row.zone && !selectingOnBoard) {
      // A single available mana action can be confirmed in place. Opening
      // the viewer over the source here would swallow the second tap.
      if (touch && boardMotion && !combatSelection && directMana?.(row.card.id)) {
        const at = performance.now();
        const second = previousTouch?.key === row.key && previousTouch.id === row.card.id
          && previousTouch.view === boardMotion.view && at - previousTouch.at <= 850;
        if (!second) manaTouch.current = { key: row.key, id: row.card.id, view: boardMotion.view, at };
        examine(row, !second, anchor);
        activate?.(row, undefined, !second);
        return;
      }
      examine(row, true, anchor);
      activate?.(row, undefined, true);
      display.showPanel("viewer", anchor);
      return;
    }
    activate?.(row, undefined, detail > 0 && !repeated);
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
    const forming = spawning.get(row.key);
    if (forming !== undefined) style = { ...style, opacity: Math.max(0, Math.min(1, (forming - .57) * 3)) };
    const combat = ref && combatSelection?.selected.includes(ref) ? "selected"
      : ref && combatSelection?.refs.includes(ref) ? "available" : undefined;
    return <SceneCardAnchor key={row.key} row={printRow(row)} sleeve={sleeves.get(row.seat)?.image} style={style} flat={flat} missingArtwork={missingArtwork}
      projection={motionEnabled && perspective && !flat && !interactive ? size : undefined}
      library={row.zone === "lib" ? { top: libraries.get(row.seat), light: evolves(sleeves.get(row.seat)?.style) ? sleeves.get(row.seat) : undefined, animate: motionEnabled,
        projection: perspective && !flat && !interactive ? size : undefined } : undefined}
      tabIndex={keyboard.tabIndex(row.key)}
      targeted={Boolean(ref && !row.zone && cardTargets?.includes(ref))}
      candidate={Boolean(!row.zone && ref && !payment?.eligible.length && spellTargets?.includes(ref))}
      payment={!ref || row.zone ? undefined : payment?.selected.includes(ref) ? "selected"
        : payment?.eligible.includes(ref) ? "eligible" : undefined}
      interactive={interactive || compact} stackSource={source?.key === row.key} choiceHighlight={choiceHighlight?.key === row.key}
      traveling={(ref !== undefined && (traveling.has(ref) || zoneFlights.has(ref))) ||
        (row.zone === "lib" && zoneFlights.has("lib:" + row.seat))}
      combat={combat} examine={examine} choose={choose}
      register={node => {
        if (node) anchors.current.set(row.key, node); else anchors.current.delete(row.key);
      }} />;
  }

  const stackRibbon = compact && compactStack && rail && <CompactStack seats={overview} overview={compactStack}
        hand={hasHandEntries && !tucked} open={display.panel==="activity"&&compactStack.shown}
        onStack={trigger=>display.showPanel("activity",trigger)}
        onSeat={id=>{
          display.closePanel();
          if (watchFocus) watchFocus.follow(id);
          else if (id!==present.local) pickOpponent(id);
          field.current?.focus({preventScroll:true});
        }} />;
  const boardControls = (controls || flatOnly || Boolean(out?.length)) && <div className={styles.boardControls} data-player-tools={pair || undefined} data-fan-occluder data-next-on-stack={watching && !!stackRibbon || undefined}
    onFocusCapture={watching && compact && display.panel ? display.closePanel : undefined}>
    {!(watching && compact) && Boolean(out?.length) && <ul className={styles.outSeats} aria-label="Players out of the game">
      {out?.map(seat => <li key={seat.id} tabIndex={-1} data-out-seat={seat.id} title={seat.name}
        aria-label={seat.name === "Seat " + seat.id ? seat.name + ", out" : "Seat " + seat.id + ", " + seat.name + ", out"}>
        <b>{seat.id}</b><span>Out</span>
      </li>)}
    </ul>}
    {watching && stackRibbon}
    {controls}
    {flatOnly && <span className={styles.boardMode} role="status">2D board</span>}
    {canRetryScene && <button className={styles.restore} type="button" onClick={() => setFailed(false)}>Retry 3D board</button>}
  </div>;

  const combatDrag = useCombatDrag(combatGuide?.drag, ref => {
    const row = layout.cards.find(card => !card.zone && card.card?.id === ref);
    if (row) choose(row);
  });
  const battlefield = finalScenery ? <MeridianFinale world={world} motion={motionEnabled} /> : (
    <div ref={field} id="meridian-battlefield" tabIndex={-1} role="region" aria-label="Null Priority battlefield"
      inert={finished} data-meridian-final={finished ? world ?? "felt" : undefined}
      className={styles.field} data-testid="meridian-field" data-static-scene={!motionEnabled || undefined} data-field-renderer={flat ? "dom" : "webgl"} data-field-camera={perspective ? "perspective" : "orthographic"}
      data-board-captured={Boolean(captured) || undefined}
      onFocusCapture={keyboard.onFocus} onKeyDown={keyboard.onKeyDown}
      {...combatDrag}
      onPointerDownCapture={event => {
        combatDrag.onPointerDownCapture(event);
        if (scenePending && event.isPrimary) startupPointer.current = event.pointerId;
      }}>
      {!watching && !preview && ownSeat && <YourTurn observation={seatObservation} motion={motionEnabled}
        active={currentSeats.some(seat => seat.id === ownSeat && seat.active === true)} />}
      {!flat && <ProjectedFocus />}
      {scenePending && <TerrainBridge world={world} perspective={perspective}/>}
      <div className={styles.canvas} data-field-paint data-scene-loading={scenePending || undefined}
        style={captured ? { width: size.width, height: size.height } : undefined}>
        {!flatOnly && layout.seats.length > 0 && <SceneBoundary failure={unsupported}>
          <Suspense fallback={null}>
            <BoardCanvas waitForTerrain={opening} candidates={payment?.eligible.length ? undefined : spellTargets} payment={payment} volley={motionEnabled ? volley : undefined} matches={prints} size={size} world={world} effects={effects}
              exploring={motionEnabled && !selectingOnBoard && !captured && !combatSelection} sleeves={sleeves} layout={prints.size ? { ...layout, cards: layout.cards.map(printRow) } : layout}
              highlighted={hovered ?? choiceHighlight?.key} cardTargets={cardTargets} stackSource={source?.key} sourceSeat={sourceSeat}
              combatSelection={combatSelection} inspect={(row, entered, member) => examine(row, entered, undefined, member)}
              activate={(row, detail) => choose(row, undefined, false, detail)} perspective={perspective} unavailable={unsupported} ready={ready}
              onArtworkFallbacks={setMissingArtwork}
              contactDriver={combatMotion === "amount" ? undefined : contactDriver} seatObservation={motionEnabled ? seatObservation : seatObservation && { ...seatObservation, online: false, emotes: [] }}
              boardMotion={animatedMotion} zoneFlights={motionEnabled ? hiddenFlights : undefined} traveling={motionEnabled ? traveling : undefined}
              arrivals={arrivals} arrivalStyle={import.meta.env.VITE_TABLETOP_ARRIVALS_ENABLED === "0" ? "neutral" : arrivalStyle} />
          </Suspense>
        </SceneBoundary>}
      </div>
      {!flat && size.width > 0 && size.height > 0 && <svg aria-hidden="true" data-zone-glass className={styles.zoneGlass}
        viewBox={"0 0 "+size.width+" "+size.height} preserveAspectRatio="none">
        {layout.cards.filter(row=>row.zone && !row.count).map(row=>{
          const point=(x:number,y:number)=>perspective ? perspectivePoint({x,y},size,placementFace(row)) : {x,y};
          const corners=[point(row.x,row.y),point(row.x+row.width,row.y),
            point(row.x+row.width,row.y+row.height),point(row.x,row.y+row.height)];
          return <polygon key={row.key} points={corners.map(p=>p.x+","+p.y).join(" ")}/>;
        })}
      </svg>}
      {!flat && world && motionEnabled && !captured && !combatSelection && !selectingOnBoard &&
        <button type="button" className={atmosphere.discover} data-explore-scenery=""
          onClick={()=>field.current?.querySelector("canvas[data-environment]")?.dispatchEvent(new Event("meridian-explore"))}
          onKeyDown={e=>{if(e.key===" "||e.key==="Enter")e.stopPropagation();}}>
          {worlds[world].name} · {worlds[world].caption}
        </button>}
      {!flat&&(world==="library"||world==="transit")&&motionEnabled&&!captured&&!combatSelection&&!selectingOnBoard&&size.width>=750&&
        <button type="button" className={atmosphere.discover} data-explore-scenery=""
          onClick={()=>field.current?.querySelector("canvas[data-resident-box]")?.dispatchEvent(new Event("meridian-resident"))}
          onKeyDown={e=>{if(e.key===" "||e.key==="Enter")e.stopPropagation();}}>
          {world==="library"?"Consult the archivist":"Greet the wayfinder"}
        </button>}
      {!flat&&world==="grove"&&motionEnabled&&!captured&&!combatSelection&&!selectingOnBoard&&size.width>=750&&
        <button type="button" className={atmosphere.discover} data-explore-scenery=""
          onClick={()=>field.current?.querySelector("canvas[data-stag-box]")?.dispatchEvent(new Event("meridian-stag"))}
          onKeyDown={e=>{if(e.key===" "||e.key==="Enter")e.stopPropagation();}}>Greet the stag</button>}
      {!watching && !pair && boardControls}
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
      {layout.seats.map(entry => (
        <MeridianSeatSection
          key={entry.seat.id}
          entry={entry}
          lanes={layout.lanes}
          size={size}
          ownSeat={ownSeat}
          watching={watching}
          preview={preview}
          flat={flat}
          motionEnabled={motionEnabled}
          selectingOnBoard={selectingOnBoard}
          captured={Boolean(captured)}
          openingSeats={openingSeats}
          reconnectingSeats={reconnectingSeats}
          combatSelection={combatSelection}
          spellTargets={spellTargets}
          seatObservation={seatObservation}
          boardMotion={boardMotion}
          target={target}
          sourceSeat={sourceSeat}
          sleeves={sleeves}
          navigation={navigation}
          anchors={anchors}
          tabIndex={keyboard.tabIndex}
          wells={keyboard.cardsByGroup.get(boardWellsKey(entry.seat.id))}
          cardsForLane={laneKey => keyboard.cardsByGroup.get(laneKey)}
          projectRect={projectRect}
          cardRect={cardRect}
          cardAnchor={cardAnchor}
          setPage={setPage}
          targetSeat={targetSeat}
          openEmotes={openEmotes}
          onKnownHand={onKnownHand}
        />
      ))}
      {!watching && !pair && stackRibbon}
      {!preview && <ArrivalOverlay active={arrivals} project={cardRect} />}
      {combatHitCuesEnabled && boardMotion && <CueLayer key={boardMotion.scope} view={boardMotion.view}
        driver={contactDriver} combatMotion={combatMotion} motionEnabled={motionEnabled} />}
      {hand && <div className={styles.hand} data-tucked-hand={tucked || undefined} data-peek={showingHand || undefined}
        data-reserve-hand-controls={Boolean(handControls) || undefined}
        onFocusCapture={() => { if (tucked) setPeeking(true); }}
        onBlurCapture={event => {
          const next = event.relatedTarget;
          if (showingHand && !(next instanceof Element &&
            (event.currentTarget.contains(next) || next.closest("[data-hand-toggle]")))) setPeeking(false);
        }}
        onKeyDownCapture={event => {
          if (showingHand && event.key === "Escape" && !event.currentTarget.querySelector("[data-dragging]")) {
            event.preventDefault();
            event.stopPropagation();
            returnToBoard();
          }
        }}>{hand}</div>}
      {handControls && <div className={styles.handControls} data-fan-occluder>{handControls}</div>}
      {!preview && motionEnabled && <ZoneMotionLayer followed={followed}
        viewpoint={[size.width,size.height,compact && opponent?.id].join("/")} inspectSpell={(selectingOnBoard && !spellTargets?.some(ref=>stackRefs.includes(ref))) || combatSelection || captured ? undefined : inspectSpell} edition={selectedPrints.edition} matched={prints} motion={animatedMotion} sleeves={sleeves} ownSeat={ownSeat}
        renderer={renderer} prints={publicPrints} onLands={setTraveling} arrivalStyle={arrivalStyle} />}
      {!preview && <LibraryShuffleLayer motion={boardMotion} sleeves={sleeves} motionEnabled={motionEnabled} />}
      {!preview && <OutcomeMotionLayer matched={prints} onZoneFlights={setZoneFlights} sleeves={sleeves} prints={publicPrints} edition={selectedPrints.edition} motion={boardMotion} renderer={renderer} layout={layout} motionEnabled={motionEnabled} />}
      {pile?.stack && attachedTo && <AttachmentFan size={size} host={cardRect(attachedTo)} pile={cardRect(pile)}
        row={pile} cards={printsFor(pile.stack)} eligible={navigation?.eligible} animate={motionEnabled}
        inspect={inspect} pick={card => {
          spread.dismiss();
          activate?.(pile, card, true);
        }} />}
      {opened && members && <div ref={gallery} data-zone-gallery="" className={styles.gallery} data-fan-occluder
        popover="auto" role="dialog" aria-label={galleryTitle}
        data-command-gallery={commandGallery || undefined}
        data-attachment-gallery={equipment || undefined}
        data-battlefield-group={Boolean(group) || undefined}
        style={equipment ? { "--columns": Math.min(5, members.length) } as CSSProperties : groupAnchor ? {
          left: Math.max(9, Math.min(groupAnchor.right + 9, window.innerWidth - 349)),
          top: Math.max(9, Math.min(groupAnchor.top - 26, window.innerHeight - 235)),
        } : undefined}
        onToggle={event => { if (event.newState === "closed") close(); }}>
        <header><strong>{galleryTitle}</strong>
          {commandGallery && <small>Seat {opened.seat}</small>}
          {equipment && <small>{members.length} attached</small>}
          <button type="button" onClick={() => gallery.current?.hidePopover()}>Close</button></header>
        {equipment ? <AttachmentCards row={opened} cards={printsFor(members)}
          eligible={navigation?.eligible} inspect={inspect} pick={card => {
            gallery.current?.hidePopover();
            activate?.(opened, card, true);
            if (compact && !selectingOnBoard && rail) display.showPanel("viewer");
          }} /> : group ? <MeridianBattlefieldGroup key={open.key} row={opened} mana={groupMana?.(opened) ?? []}
          inspect={inspect} activate={activate} close={() => gallery.current?.hidePopover()} /> : <div data-command-members={commandGallery ? members.length : undefined}>
          {members.map((card, index) => {
            const tax = commandGallery ? opened.taxes?.[index] : undefined;
            const description = [tax !== undefined && `Commander tax +${tax}`, card.playable && "Action available"].filter(Boolean).join(". ");
            return <button type="button" aria-label={card.name} key={card.id}
            data-eligible-target={opened.relation && navigation?.eligible.has(card.id) || undefined}
            data-playable={card.playable || undefined} aria-description={description || undefined}
            onFocus={event => inspect?.(card.id, event.currentTarget, true)}
            onBlur={event => inspect?.(card.id, event.currentTarget, false)}
            onMouseEnter={event => inspect?.(card.id, event.currentTarget, true)}
            onMouseLeave={event => inspect?.(card.id, event.currentTarget, false)}
            onClick={() => {
              gallery.current?.hidePopover();
              activate?.(opened, card);
              if (compact && !opened.zone && !selectingOnBoard && rail) display.showPanel("viewer");
            }}>
            {(card.art || commandGallery) && <img key={card.art} src={card.art || meridianCardBackImage()} alt="" draggable={false}
              onError={commandGallery ? event => {
                // Keep both partner footprints stable if the remote print
                // fails. The adjacent name and tax stay fully readable.
                const image = event.currentTarget;
                if (image.src !== meridianCardBackImage()) image.src = meridianCardBackImage();
              } : undefined} />}
            {commandGallery ? <span>
              <strong>{card.name}</strong>
              {tax !== undefined && <small className={styles.commandTax}>Commander tax +{tax}</small>}
              {card.playable && <span>Action available</span>}
            </span> : card.name}
          </button>;
          })}
        </div>}
      </div>}
    </div>
  );

  return <div className={styles.frame} data-meridian-frame={preview ? "preview" : "live"}
    data-player-pair={pair || undefined} data-watch-grid={grid || undefined} data-compact-table={compact || undefined} data-compact-hand={handClearance > 48 || undefined}
    style={compact ? {"--compact-reserve":handClearance+"px"} as CSSProperties : undefined}
    data-wide-table={ultrawide || undefined}
    onKeyDown={display.closeOnEscape} onFocusCapture={display.closeOnBoardFocus}
    onGotPointerCapture={event => {
      if (!captured && boardMotion && event.target instanceof Element && event.target.closest("[data-fan-entry]")) {
        setCapture({ pointerId: event.pointerId, motion: boardMotion, size, compact, pair, ultrawide,
          opponent: opponent?.id, handClearance, pages });
      }
    }}
    onLostPointerCapture={event => { if (event.pointerId === captured?.pointerId) setCapture(undefined); }}>
    {compact && !finished && <CompactTableControls showingHand={showingHand} navigation={navigation} tools={pair ? <>{stackRibbon}{boardControls}</> : undefined} seats={overview} out={out} local={present.local}
      opponent={watching ? followed : opponent?.id} panel={display.panel} onPanel={rail ? display.togglePanel : undefined}
      onHand={hasHandEntries ? () => {
        if (showingHand) { returnToBoard(); return; }
        display.closePanel();
        field.current?.querySelector<HTMLButtonElement>("[data-fan-entry]")?.focus();
      } : undefined}
      onSeat={seat => {
        if (watchFocus) {
          display.closePanel();
          watchFocus.follow(followed === seat ? "" : seat);
        } else if (seat === present.local) field.current?.focus();
        else pickOpponent(seat);
      }} />}
    <div ref={watchArea} className={styles.fieldArea} data-watching={watching || undefined}
      tabIndex={watching ? -1 : undefined} role={watching ? "group" : undefined} aria-label={watching ? "Spectator board" : undefined}>
      {watching && boardControls}
      {battlefield}
    </div>
    {rail && <aside onClick={event => {
      if (compact && (event.target as Element).closest('.inline-activation[aria-disabled="false"]')) display.closePanel();
    }} ref={display.panelRef} id="meridian-table-panel" tabIndex={-1} className={styles.rail}
      data-meridian-rail data-meridian-sheet={compact ? display.panel : undefined}
      hidden={compact && (finished || !display.panel)}
      aria-label={compact && display.panel === "viewer" ? "Card viewer panel"
        : display.panel === "zones" ? "Zones panel"
          : compact ? "Activity and stack panel" : "Card viewer, stack and activity"} data-fan-occluder>
      {rail}
      {compact && display.panel === "zones" && <CompactZones rows={layout.cards.filter(row => row.zone)}
        onZone={(row, anchor) => { display.closePanel(); choose(row, anchor); }} />}
    </aside>}
    {rail && <StackMotionLayer motion={boardMotion} renderer={renderer} motionEnabled={motionEnabled} />}
  </div>;
}
