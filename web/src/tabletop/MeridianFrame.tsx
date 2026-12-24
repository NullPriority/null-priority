import { Component, lazy, Suspense, useCallback, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { ProjectedFocus } from "./scene/ProjectedFocus";
import { interfaceSound } from "./audio/interfaceSound";
import { CommanderDamage, SeatManaPool } from "../TableStatus";
import { list,record } from "../choices";
import { usePrintContinuity } from "./motion/usePrintContinuity";
import { useMatchBoardPrints, type BoardPrint } from "../MatchArtwork";
import type { JsonValue } from "../generated/protocol";
import { withEnteringCreatures } from "./EnteringAttackers";
import { useCombatDrag, type CombatGuide } from "./MeridianCombat";
import type { TableObjectSelection } from "../PublicActionDraft";
import { OpponentZones } from "./OpponentZones";
import { CompactStack, type StackOverview } from "./CompactStack";
import { CompactTableControls, CompactZones, useMeridianDisplay } from "./CompactTableControls";
import { SceneCardAnchor } from "./SceneCardAnchor";
import { liveBattlefieldGroup, selectBattlefieldGroup, type BattlefieldGroupSelection } from "./battlefieldGroup.ts";
import { combatHitCuesEnabled } from "./renderingOptions";
import { LanePager } from "./LanePager";
import { choiceOpponent, type ChoiceNavigation, type LaneBrowse } from "./scene/choiceNavigation";
import { MeridianBattlefieldGroup, type GroupManaAction } from "./MeridianBattlefieldGroup";
import { useHitReadout } from "./motion/useHitReadout";
import type { useLoopPlayback } from "../useLoopPlayback";
import { useSeatReflow } from "./useSeatReflow";
import { useTapLabels } from "./motion/useTapLabels";
import { useAttachmentPeek } from "./scene/useAttachmentPeek";
import { useRemovalLayout } from "./motion/useRemovalLayout";
import { useMeridianAudio } from "./audio/useMeridianAudio";
import type { CombatMotion } from "./renderingOptions";
import type { Loadout } from "./motion/effectLibrary";
import { worlds, type World } from "./scene/worlds";
import { captions, defaultFigure, isFigure } from "./motion/figureCatalog";
import type { SeatAvatarObservation, SeatEmote } from "./motion/seatAvatarMotion";
import CueLayer from "./motion/CueLayer";
import { StackMotionLayer } from "./motion/StackMotionLayer";
import { TerrainBridge } from "./scene/TerrainBridge";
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
import { OpponentHand } from "./OpponentHand";
import { evolves, sleevesFor, stockSleeve, type Sleeve, type SleeveStyle } from "./sleeveArt";
import { useLibraryHistory } from "./LibraryWitness";
import { dropOutline } from "./handDrop";
import {crossTable} from "./scene/atlas/livingPlacement";
import { guideHeight, laneLabelHeight, layoutBoard, mapPlayWidth, layoutPlayerBoard, layoutWatchBoard, perspectiveBounds, perspectivePoint, placementFace, type CardPlacement, type Rect, type SceneCard, type SceneSeat } from "./scene/boardLayout";
import styles from "./meridianFrame.module.css";
import "./boardGallery.css";
import feedback from "./seatFeedback.module.css";
import "./desktopScale.css";
import "./compactPayment.css";
import atmosphere from "./atmosphere.module.css";

const BoardCanvas = lazy(() => import("./scene/BoardCanvas"));

type Props = Readonly<{
  finished?: boolean;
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

type OpenGallery = { key: string; group?: BattlefieldGroupSelection; origin: Rect; anchor?: DOMRect; scope?: string };
type CapturedBoard = {
  pointerId: number; motion: BoardMotion; size: RectSize; compact: boolean; pair: boolean; ultrawide: boolean;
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

// Expiring a text bubble must not re-render the 3D table.
function SeatName({ seat, emote }: { seat: SceneSeat; emote?: SeatEmote }) {
  const [visible, setVisible] = useState<string>();
  useLayoutEffect(() => {
    const remaining = (emote?.captionUntil ?? 0) - performance.now();
    if (!emote?.preset || remaining <= 0 || document.hidden) { setVisible(undefined); return; }
    setVisible(emote.id);
    const clear = () => setVisible(undefined);
    const timer = window.setTimeout(clear, remaining);
    document.addEventListener("visibilitychange", clear);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("visibilitychange", clear);
    };
  }, [emote]);
  const speech = emote?.preset && visible === emote.id ? captions[emote.preset] : undefined;
  return <strong data-default-name={!speech && seat.name === "Seat " + seat.id || undefined} data-emote-seat={speech ? seat.id : undefined}>{speech ?? seat.name}</strong>;
}

// Listen to the turn boundary independently of the audio renderer. A full
// snapshot after reconnect establishes the baseline, never a second chime.
function YourTurn({ observation, active, motion }: {
  observation?: SeatAvatarObservation; active: boolean; motion: boolean;
}) {
  const scope = observation?.online ? observation.scope : undefined;
  const turn = observation?.turn;
  const previous = useRef<{scope?: string; turn?: number}>({});
  const [visible, setVisible] = useState(false);
  useLayoutEffect(() => {
    const last = previous.current;
    previous.current = { scope, turn };
    if (!scope || last.scope !== scope || !active || !turn || last.turn === undefined || turn <= last.turn) {
      setVisible(false);
      return;
    }
    interfaceSound("turn");
    setVisible(true);
    const timer = window.setTimeout(() => setVisible(false), 1800);
    return () => window.clearTimeout(timer);
  }, [scope, turn, active]);
  return visible ? <div className={feedback.yourTurn} data-motion={motion || undefined}
    role="status" data-testid="your-turn-banner">Your turn</div> : null;
}

export default function MeridianFrame({ finished, seats: currentSeats, playback, ownSeat, out, openingSeats, reconnectingSeats, watching = false, watchFocus, hand, hasHandEntries = Boolean(hand), handControls, rail, controls, compactStack, stackFocus, inspectSpell, choiceFocus, selectingOnBoard, choiceStep, choiceSource, fieldAbility, combatSelection, combatGuide, seatObservation, boardMotion, preview, arrivalStyle = "neutral", perspective = true,
  directMana, sceneEnabled = true, motionEnabled: allowMotion = true, combatMotion="impact", inspect, activate, groupMana, spellTargets, cardTargets, payment, targetSeat, openEmotes, sleeve, botSleeves, onKnownHand, world, effects }: Props) {
  // Keep the previously visible battlefield while an approved prefix is
  // being shown. Never bridge a reconnect, principal or timeline change.
  const before = useRef<{ scope: string; rows: readonly SceneSeat[] } | null>(null);
  const volley = playback?.volley;
  useLayoutEffect(() => {
    if (!boardMotion || preview) before.current = null;
    else if (!volley) before.current = { scope: boardMotion.scope, rows: currentSeats };
  }, [currentSeats, boardMotion, preview, volley]);
  const prior = before.current;
  const seats = !volley || !prior || prior.scope !== boardMotion?.scope ? currentSeats : currentSeats.map(seat => {
    const previous = prior.rows.find(item => item.id === seat.id);
    if (!previous || !playback) return seat;
    if (playback.lives.has(seat.id)) return { ...seat, lanes: previous.lanes, hand: previous.hand,
      zones: { ...previous.zones, lib: { count: previous.zones.lib.count } } };
    const original = previous.lanes.creatures.find(card => card.id === volley.feeder);
    if (!original || original.faceDown) return seat;
    const count = (card: typeof original) => card.counters?.find(([kind]) => kind === "+1/+1")?.[1] ?? 0;
    // Only interpolate a confirmed one-per-repeat change, never guess a buff.
    const creatures = seat.lanes.creatures.map(card => {
      if (card.id !== original.id || card.faceDown || count(card) - count(original) !== playback.total) return card;
      const start = original.stats?.split("/").map(Number);
      const end = card.stats?.split("/").map(Number);
      const linear = start?.length === 2 && end?.length === 2 && start.every((n,i) => end[i] - n === playback.total);
      return { ...card, stats: linear ? start.map(n => n + playback.played).join("/") : card.stats,
        counters: card.counters?.map(([name, n]) => [name, name === "+1/+1" ? count(original) + playback.played : n] as const) };
    });
    return { ...seat, lanes: { ...seat.lanes, creatures } };
  });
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
  const stableLayout = useRemovalLayout(survivors, animatedMotion, !flat && !captured && !preview);
  const layout = useAttachmentPeek(stableLayout,field,hovered,choiceFocus,cardTargets,motionEnabled && !captured);
  useTapLabels(anchors.current, flat || preview ? undefined : animatedMotion, layout, size, perspective);
  useMeridianAudio({ field, board: preview ? undefined : boardMotion, observation: seatObservation, world, effects,
    volley: motionEnabled ? volley : undefined,
    layout, width: size.width, animated: motionEnabled && !flat, contacts: combatMotion !== "amount" });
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
  const arrivals = usePermanentArrivals(field, allowMotion ? boardMotion : undefined, layout, arrivalStyle,
    renderer, Boolean(preview || choiceFocus || combatSelection), currentPrints);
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
    if ((row.zone && row.zone !== "gy" && row.zone !== "ex") || row.relation || !row.card) return [];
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
    const combat = ref && combatSelection?.selected.includes(ref) ? "selected"
      : ref && combatSelection?.refs.includes(ref) ? "available" : undefined;
    return <SceneCardAnchor key={row.key} row={printRow(row)} sleeve={sleeves.get(row.seat)?.image} style={style} flat={flat} missingArtwork={missingArtwork}
      library={row.zone === "lib" ? { top: libraries.get(row.seat), light: evolves(sleeves.get(row.seat)?.style) ? sleeves.get(row.seat) : undefined, animate: motionEnabled,
        projection: perspective && !flat && !interactive ? size : undefined } : undefined}
      tabIndex={keyboard.tabIndex(row.key)}
      targeted={Boolean(ref && !row.zone && cardTargets?.includes(ref))}
      candidate={Boolean(!row.zone && ref && !payment?.eligible.length && spellTargets?.includes(ref))}
      payment={!ref || row.zone ? undefined : payment?.selected.includes(ref) ? "selected"
        : payment?.eligible.includes(ref) ? "eligible" : undefined}
      interactive={interactive || compact} stackSource={source?.key === row.key} choiceHighlight={choiceHighlight?.key === row.key}
      traveling={ref !== undefined && traveling.has(ref)}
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
  const battlefield = (
    <div ref={field} id="meridian-battlefield" tabIndex={-1} role="region" aria-label="Null Priority battlefield"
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
            <BoardCanvas candidates={payment?.eligible.length ? undefined : spellTargets} payment={payment} volley={motionEnabled ? volley : undefined} matches={prints} size={size} world={world} effects={effects}
              exploring={motionEnabled && !selectingOnBoard && !captured && !combatSelection} sleeves={sleeves} layout={prints.size ? { ...layout, cards: layout.cards.map(printRow) } : layout}
              highlighted={hovered ?? choiceHighlight?.key} cardTargets={cardTargets} stackSource={source?.key} sourceSeat={sourceSeat}
              combatSelection={combatSelection} inspect={(row, entered, member) => examine(row, entered, undefined, member)}
              activate={(row, detail) => choose(row, undefined, false, detail)} perspective={perspective} unavailable={unsupported} ready={ready}
              onArtworkFallbacks={setMissingArtwork}
              contactDriver={combatMotion === "amount" ? undefined : contactDriver} seatObservation={motionEnabled ? seatObservation : seatObservation && { ...seatObservation, online: false, emotes: [] }}
              boardMotion={animatedMotion} zoneFlights={motionEnabled ? zoneFlights : undefined} traveling={motionEnabled ? traveling : undefined}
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
      {layout.seats.map(({ seat, avatar, header, local, zoneDock, ...rect }) => {
        const visibleAvatar = projectRect(avatar, 2);
        const visibleHeader = projectRect(header);
        const choosingHand = openingSeats?.includes("pilot:" + seat.id);
        const targetable = combatSelection?.refs.includes(seat.id) === true;
        const spellTarget = spellTargets?.includes(seat.id);
        const avatarCenter = visibleAvatar.y + visibleAvatar.height / 2;
        const headerCenter = visibleHeader.y + visibleHeader.height / 2;
        const hitArea = {
          "--seat-target-left": Math.max(0, visibleHeader.x - visibleAvatar.x) + "px",
          "--seat-avatar-width": visibleAvatar.width + "px",
          "--seat-name-half": Math.max(14, visibleHeader.height / 2) + "px",
          minHeight: visibleAvatar.height + 2 * Math.abs(avatarCenter - headerCenter),
        } as CSSProperties;
        const choice = seatObservation?.figures?.[seat.id];
        const model = isFigure(choice) ? choice : defaultFigure(seat.id);
        const portrait = `url(/assets/figures/${model}.webp)`;
        if (seat.retiring) return <div className={styles.retiringSeat} key={seat.id}
          style={position(rect)} aria-hidden="true" data-retiring-seat={seat.id}>
          {flat && <span className={styles.portrait}
            style={{ ...position(visibleAvatar, rect), backgroundImage: portrait }} />}
          <strong style={{ left: visibleAvatar.x - rect.x, top: visibleAvatar.y + visibleAvatar.height - rect.y - 4,
            width: visibleAvatar.width }}>Out</strong>
        </div>;
        const label = [`Seat ${seat.id}, ${seat.name}, ${seat.life} life, ${seat.hand} in hand`,
          seat.active ? "Active turn" : "", seat.priority ? "Priority" : "", targetable ? "Eligible combat target" : spellTarget ? "Eligible target" : ""]
          .filter(Boolean).join(", ");
        const permanentCount = Object.values(seat.lanes).reduce((sum, lane) => sum + lane.length, 0);
        const seatKey = boardSeatKey(seat.id);
        const gesture = !watching && !preview && seat.id === ownSeat && !selectingOnBoard && !targetable
          && !combatSelection && !captured && !spellTarget ? openEmotes : undefined;
        const wells = keyboard.cardsByGroup.get(boardWellsKey(seat.id));
        return <section className={styles.seat} key={seat.id} style={{ ...position(rect), "--seat": seat.accent } as CSSProperties}
          data-seat={seat.id} data-has-priority={seat.priority || undefined} data-local-seat={local || undefined} aria-label={"Seat " + seat.id + ", " + seat.name} data-testid={"player-" + seat.id}>
          <div className={styles.header} style={position(visibleHeader, rect)}>
            <button className={styles.seatName} type="button" style={hitArea}
              onClick={event => {
                if (gesture) gesture(event.currentTarget.querySelector<HTMLElement>("[data-meridian-avatar]") ?? event.currentTarget);
                else targetSeat?.(seat.id);
              }} aria-haspopup={gesture ? "dialog" : undefined}
              data-board-nav-key={seatKey} tabIndex={keyboard.tabIndex(seatKey)}
              ref={node => { if (node) anchors.current.set(seatKey, node); else anchors.current.delete(seatKey); }}
              aria-label={label} aria-description={[choosingHand && "Choosing hand", seat.counterSummary, gesture && "Table emotes"].filter(Boolean).join(". ") || undefined}
              data-seat-target={seat.id} data-spell-target={spellTarget || undefined} data-combat-choice={targetable ? "available" : undefined}>
              <span aria-hidden="true" className={styles.avatarTarget} data-meridian-avatar={seat.id} data-figure-model={model} data-fan-occluder
                title={gesture ? "Table emotes" : seat.counterSummary || undefined} style={position(visibleAvatar, visibleHeader)}>
                {flat && <span className={styles.portrait} data-avatar-portrait={seat.id}
                  style={{ backgroundImage: portrait }} />}
              </span>
              <span data-seat-letter className={styles.seatLetter}>{seat.id}</span>
              <SeatName seat={seat} emote={seatObservation?.online
                ? seatObservation.emotes?.find(event => event.seat === seat.id) : undefined} />
              {choosingHand && <small data-choosing-hand>Choosing hand</small>}
              {seat.priority && <small>◆ Priority</small>}
              {!seat.priority && seat.active && <small>Active turn</small>}
            </button>
            {seat.id !== ownSeat && !preview && <small className={styles.seatConnection} role="status"
              aria-label={"Seat " + seat.id + " connection"}>{reconnectingSeats?.includes(seat.id) ? "Reconnecting" : null}</small>}
            <span className={styles.plinth} data-meridian-plinth data-player-ref={seat.id}
              data-volley-target={seat.id === target || undefined}
              onClick={event=>{if(!(event.target as Element).closest("[data-known-hand]"))targetSeat?.(seat.id);}}
              data-stack-source={sourceSeat === seat.id || undefined} style={{
                left: visibleAvatar.x - visibleHeader.x, top: visibleAvatar.y + visibleAvatar.height - visibleHeader.y + 1, width: visibleAvatar.width,
              }}>
              <strong aria-label={`${seat.life} life`}>{seat.life}</strong>
              {watching || ownSeat !== seat.id
                ? <OpponentHand count={seat.hand} seat={seat.id} aiming={Boolean(selectingOnBoard||combatSelection||captured)}
                    known={list(record(record(boardMotion?.view.state.players)[seat.id]).known_hand)}
                    onKnown={onKnownHand} motion={motionEnabled} image={(sleeves.get(seat.id) ?? stockSleeve("Meridian")).image} />
                : <small aria-label={`${seat.hand} cards in hand`}>{seat.hand} in hand</small>}
            </span>
            {Boolean(seat.playerCounters?.length) && <span className={feedback.playerCounters}
              data-player-counters={seat.id} title={seat.counterSummary} role="group" aria-label="Player counters"
              data-animate={motionEnabled || undefined}>
              {seat.playerCounters!.map(({ kind, amount }) => {
                const label = `${amount} ${kind} ${amount === 1 ? "counter" : "counters"}`;
                return <span className={feedback.playerCounter} key={kind} data-player-counter={kind}
                  role="img" aria-label={label} title={label}>
                  <span>{kind === "experience" ? "XP" : kind}</span>
                  <b key={amount}>{amount}</b>
                </span>;
              })}
            </span>}
            {seat.mana && Object.keys(seat.mana).length > 0 && (
              <SeatManaPool seat={seat.id} pool={seat.mana} detail={seat.manaDetail} compact />
            )}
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
              const compactLane=Boolean(lane.stackedHeader);
              const laneTitle=local && !compactLane && !lane.picker && lane.width>=140 ? lane.label : lane.label==="Other permanents" ? "Other"
                : lane.label==="Planeswalkers" ? "Walkers"
                : compactLane || lane.label.endsWith(" lands") && lane.width < 180 * Math.max(1, size.width / 1350)
                  ? lane.label.replace(/ lands$/, "") : lane.label;
              return <div className={styles.lane} key={lane.picker?.key ?? lane.key} style={position(caption, rect)} aria-label={lane.label} role="group"
                data-narrow-lane={compactLane || undefined} data-lane={lane.key}>
                <header>
                  <LanePager lane={lane} caption={laneTitle} payment={navigation?.payment}
                    combat={navigation?.combat && (navigation.combat === "block"
                      ? local ? "blocker" : "attacker" : local ? "attacker" : "defender")} onPage={setPage} />
                </header>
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
      {!preview && <OutcomeMotionLayer onZoneFlights={setZoneFlights} sleeves={sleeves} prints={publicPrints} edition={selectedPrints.edition} motion={boardMotion} renderer={renderer} layout={layout} motionEnabled={motionEnabled} />}
      {opened && members && <div ref={gallery} data-zone-gallery="" className={styles.gallery} data-fan-occluder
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
            data-eligible-target={opened.relation && navigation?.eligible.has(card.id) || undefined}
            data-playable={card.playable || undefined} aria-description={card.playable ? "Action available" : undefined}
            onFocus={event => inspect?.(card.id, event.currentTarget, true)}
            onBlur={event => inspect?.(card.id, event.currentTarget, false)}
            onMouseEnter={event => inspect?.(card.id, event.currentTarget, true)}
            onMouseLeave={event => inspect?.(card.id, event.currentTarget, false)}
            onClick={() => {
              gallery.current?.hidePopover();
              activate?.(opened, card);
              if (compact && !opened.zone && !selectingOnBoard && rail) display.showPanel("viewer");
            }}>
            {commandGallery && opened.taxes?.[index] !== undefined && <small className={styles.commandTax}>Commander tax +{opened.taxes[index]}</small>}
            {card.art && <img src={card.art} alt="" draggable={false} />}
            {card.name}
          </button>)}
        </div>}
      </div>}
    </div>
  );

  return <div className={styles.frame} inert={finished} data-meridian-final={finished ? world ?? "felt" : undefined} data-meridian-frame={preview ? "preview" : "live"}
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
    {compact && <CompactTableControls showingHand={showingHand} navigation={navigation} tools={pair ? <>{stackRibbon}{boardControls}</> : undefined} seats={overview} out={out} local={present.local}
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
      hidden={compact && !display.panel}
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
