import { useLayoutEffect, useRef, useState, type FocusEvent, type KeyboardEvent, type ReactNode, type RefObject } from "react";
import { seatHasChoice, type ChoiceNavigation } from "./scene/choiceNavigation";
import type { OutSeat } from "./seatDeparture";
import { zoneNames, type CardPlacement, type SceneSeat } from "./scene/boardLayout";
import styles from "./compactTable.module.css";
import { prefersReducedMotion, REDUCED_MOTION_QUERY } from "../reducedMotion";

export type TablePanel = "viewer" | "activity" | "zones";

const compactQuery = "(max-width: 1199px)";
const landscapeQuery = "(min-width: 540px) and (max-height: 760px) and (min-aspect-ratio: 6/5)";
const forcedColorsQuery = "(forced-colors: active)";
const wideQuery = "(min-width: 2800px) and (min-aspect-ratio: 21/9)";

function displayMode() {
  return {
    compact: window.matchMedia(compactQuery).matches,
    landscape: window.matchMedia(landscapeQuery).matches,
    forcedColors: window.matchMedia(forcedColorsQuery).matches,
    reducedMotion: prefersReducedMotion(window),
    ultrawide: window.matchMedia(wideQuery).matches,
  };
}

export function useMeridianDisplay(field: RefObject<HTMLDivElement | null>) {
  const [mode, setMode] = useState(displayMode);
  const activeMode = useRef(mode);
  const [opponent, setOpponent] = useState<string>();
  const [panel, setPanel] = useState<TablePanel>();
  const panelRef = useRef<HTMLElement>(null);
  const panelTrigger = useRef<HTMLButtonElement>(null);
  const restoreFieldFocus = useRef(false);
  const focusPanel = useRef(false);

  useLayoutEffect(() => {
    const media = [compactQuery, landscapeQuery, forcedColorsQuery, wideQuery, REDUCED_MOTION_QUERY].map(query => window.matchMedia(query));
    const change = () => {
      const next = displayMode();
      const previous = activeMode.current;
      if (!previous.compact && next.compact) {
        const focused = field.current?.ownerDocument.activeElement;
        const seat = focused?.closest<HTMLElement>("section[data-seat]");
        if (seat && field.current?.contains(seat) && !seat.hasAttribute("data-local-seat")) setOpponent(seat.dataset.seat);
        if (focused && panelRef.current?.contains(focused)) {
          setPanel(focused.closest("[data-meridian-activity-slot]") ? "activity" : "viewer");
        }
      }
      if (previous.compact && !next.compact) {
        restoreFieldFocus.current = Boolean(field.current?.ownerDocument.activeElement?.closest("[data-meridian-narrow-controls]"));
        setPanel(undefined);
      }
      activeMode.current = next;
      setMode(next);
    };
    for (const query of media) query.addEventListener("change", change);
    return () => { for (const query of media) query.removeEventListener("change", change); };
  }, [field]);

  useLayoutEffect(() => {
    if (restoreFieldFocus.current) {
      restoreFieldFocus.current = false;
      field.current?.focus({ preventScroll: true });
    }
    if (focusPanel.current && panel) {
      focusPanel.current = false;
      panelRef.current?.focus({ preventScroll: true });
    }
  }, [field, mode.compact, panel]);

  function showPanel(next: TablePanel, trigger?: HTMLButtonElement) {
    panelTrigger.current = trigger ?? null;
    focusPanel.current = true;
    setPanel(next);
  }

  function togglePanel(next: TablePanel, trigger: HTMLButtonElement) {
    if (panel === next) setPanel(undefined);
    else showPanel(next, trigger);
  }

  function closeOnEscape(event: KeyboardEvent<HTMLDivElement>) {
    if (!mode.compact || !panel || event.defaultPrevented || event.key !== "Escape") return;
    event.preventDefault();
    setPanel(undefined);
    panelTrigger.current?.focus({ preventScroll: true });
  }

  function closeOnBoardFocus(event: FocusEvent<HTMLDivElement>) {
    if (mode.compact && panel && field.current?.contains(event.target)) setPanel(undefined);
  }

  return {
    ...mode, opponent, setOpponent, panel, panelRef, showPanel, togglePanel, closePanel: () => setPanel(undefined),
    closeOnEscape, closeOnBoardFocus,
  };
}

function seatName(seat: SceneSeat) {
  const label = "Seat " + seat.id;
  return seat.name === label ? label : label + ", " + seat.name;
}

function PanelLabel({ text, short, icon }: { text: string; short: string; icon: string }) {
  return <>
    <span className={styles.panelName}>{text}</span>
    <span className={styles.glyph} aria-hidden="true">
      <svg viewBox="0 0 24 24" width="19" height="19" fill="none" stroke="currentColor"
        strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round"><path d={icon} /></svg>
      {short}
    </span>
  </>;
}

export function CompactTableControls({ seats, out, local, opponent, onSeat, panel, onPanel, onHand, tools, navigation, showingHand }: {
  showingHand?: boolean;
  navigation?: ChoiceNavigation;
  tools?: ReactNode;
  seats: readonly SceneSeat[];
  out?: readonly OutSeat[];
  local: string;
  opponent?: string;
  onSeat: (seat: string) => void;
  panel?: TablePanel;
  onPanel?: (panel: TablePanel, trigger: HTMLButtonElement) => void;
  onHand?: () => void;
}) {
  const matches = new Set(navigation ? seats.filter(seat => seatHasChoice(seat, navigation.eligible)).map(s => s.id) : []);
  const purpose = (id: string) => navigation?.combat
    ? navigation.combat === "block" ? id === local ? "blocker" : "attacker" : id === local ? "attacker" : "defender"
    : navigation?.payment ? "payment" : "target";
  const ordered = [...seats, ...(out ?? [])].sort((a, b) => a.id.localeCompare(b.id));
  return <div className={styles.controls} data-meridian-narrow-controls>
    <div className={styles.seats} role="group" aria-label="Board seats">
      {ordered.map(seat => "life" in seat ? <button key={seat.id} type="button" data-compact-seat={seat.id}
        aria-pressed={seat.id === local || seat.id === opponent}
        data-eligible-seat={matches.has(seat.id) ? purpose(seat.id) : undefined}
        aria-description={matches.has(seat.id) ? "View " + purpose(seat.id) + " choices" : undefined}
        aria-label={seatName(seat) + ", " + seat.life + " life, " + seat.hand + " in hand"}
        onClick={() => onSeat(seat.id)}>
        <strong>{seat.id}</strong><span>{seat.life}</span>
      </button> : <span key={seat.id} className={styles.out}
        aria-label={"Seat " + seat.id + ", out"}><strong>{seat.id}</strong> Out</span>)}
    </div>
    {tools}
    {onPanel && <div className={styles.panels} role="group" aria-label="Table panels">
      <button type="button" aria-controls="meridian-table-panel" aria-expanded={panel === "viewer"}
        onClick={event => onPanel("viewer", event.currentTarget)} aria-label="Card viewer"><PanelLabel text="Card viewer" short="View" icon="M2 12Q12 -2 22 12Q12 26 2 12Z M15 12A3 3 0 1 1 9 12A3 3 0 1 1 15 12" /></button>
      <button type="button" aria-controls="meridian-table-panel" aria-expanded={panel === "activity"}
        onClick={event => onPanel("activity", event.currentTarget)} aria-label="Activity and stack"><PanelLabel text="Activity and stack" short="Log" icon="M3 6H6 M9 6H21 M3 12H6 M9 12H18 M3 18H6 M9 18H21" /></button>
      <button type="button" aria-controls="meridian-table-panel" aria-expanded={panel === "zones"}
        onClick={event => onPanel("zones", event.currentTarget)} aria-label="Zones"><PanelLabel text="Zones" short="Zones" icon="M3 3H10V10H3Z M14 3H21V10H14Z M3 14H10V21H3Z M14 14H21V21H14Z" /></button>
      {onHand && <button type="button" data-hand-toggle="" onClick={onHand} aria-label={showingHand ? "Board" : "Hand"}>
        {showingHand ? <PanelLabel text="Board" short="Board" icon="M20 12H4 M11 5L4 12L11 19" />
          : <PanelLabel text="Hand" short="Hand" icon="M8 5H16V20H8Z M5 8L2 9L5 20 M19 8L22 9L19 20" />}
      </button>}
    </div>}
  </div>;
}

export function CompactZones({ rows, onZone }: {
  rows: readonly CardPlacement[];
  onZone: (row: CardPlacement, anchor: HTMLButtonElement) => void;
}) {
  const seats = [...new Set(rows.map(row => row.seat))];
  return <div className={styles.zones}>
    {seats.map(seat => <section key={seat} aria-label={"Seat " + seat + " zones"}>
      <h2>Seat {seat}</h2>
      <div>
        {rows.filter(row => row.seat === seat).map(row => <button key={row.key} type="button"
          onClick={event => onZone(row, event.currentTarget)}>
          {row.zone && zoneNames[row.zone]}{row.zone === "cmd" && row.count === 1 ? "" : " " + (row.count ?? 0)}
        </button>)}
      </div>
    </section>)}
  </div>;
}
