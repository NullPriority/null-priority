import type { CSSProperties, KeyboardEvent, PointerEvent as ReactPointerEvent, ReactNode } from "react";
import type { layoutFan } from "./fanLayout";
import { ManaText, spokenMana } from "../ManaText";
import type { FanEntry } from "./Fan";
import styles from "./fan.module.css";

type FanLayout = ReturnType<typeof layoutFan>;
type FanSlotData = FanLayout["slots"][number];

interface FanSlotProps<Entry extends FanEntry> {
  slot: FanSlotData;
  index: number;
  entry: Entry;
  entriesCount: number;
  layout: FanLayout;
  presented: FanLayout;
  rest: FanSlotData;
  hot: string | undefined;
  hotIndex: number;
  activeIndex: number;
  position: number;
  left: number;
  right: number;
  gutter: number;
  desktop: boolean;
  spread: boolean;
  sweeping: boolean;
  showSummary: boolean;
  highlightPlayable?: boolean;
  reorderable: boolean;
  selectedId?: string;
  selectedCards?: readonly string[];
  chosen?: string;
  offset?: { x: number; y: number; ready: boolean; destination?: number };
  renderFace: (entry: Entry) => ReactNode;
  setButtonRef: (id: string, node: HTMLButtonElement | null) => void;
  onKeyDown: (event: KeyboardEvent<HTMLButtonElement>, index: number) => void;
  onFocus: (id: string, index: number) => void;
  onBlur: (id: string) => void;
  onKeyboardActivate: (entry: Entry) => void;
  onPointerDown: (event: ReactPointerEvent<HTMLButtonElement>, entry: Entry, index: number) => void;
  onPointerUp: (event: ReactPointerEvent<HTMLButtonElement>) => void;
  onPointerCancel: () => void;
  onLostPointerCapture: (id: string) => void;
}

export function FanSlot<Entry extends FanEntry>({
  slot,
  index,
  entry,
  entriesCount,
  layout,
  presented,
  rest,
  hot,
  hotIndex,
  activeIndex,
  position,
  left,
  right,
  gutter,
  desktop,
  spread,
  sweeping,
  showSummary,
  highlightPlayable,
  reorderable,
  selectedId,
  selectedCards,
  chosen,
  offset,
  renderFace,
  setButtonRef,
  onKeyDown,
  onFocus,
  onBlur,
  onKeyboardActivate,
  onPointerDown,
  onPointerUp,
  onPointerCancel,
  onLostPointerCapture,
}: FanSlotProps<Entry>) {
  const raised = hot === entry.id;
  const dragging = raised && !!offset;
  const to = offset?.destination;
  const ready = dragging && (to !== undefined ? `Move to ${to + 1} / ${entriesCount}` :
    highlightPlayable && offset.ready && entry.dropHint);
  const order = selectedCards?.indexOf(entry.id) ?? -1;
  const selected = order >= 0 || entry.id === selectedId || chosen === entry.id;
  // Keep the captured source mounted at its original index. On a
  // small hand its neighbours make room at the insertion point.
  const displaced = to !== undefined && !sweeping && !raised && slot.index >= Math.min(to, hotIndex)
    && slot.index <= Math.max(to, hotIndex) ? layout.slots[index + Math.sign(hotIndex - to)] : undefined;
  // Place the button centre on the exposed part of the print, not
  // under the neighbour painted above it. The transformed face owns
  // all its visible pixels. The proportional long-hand rail is separate.
  const side = spread && slot.index > hotIndex ? 1 : -1;
  const neighbour = presented.slots[index - side];
  const edge = (s: FanSlotData) => {
    const radians = s.angle * Math.PI / 180;
    return s.x + side * layout.width / (2 * Math.cos(radians))
      - Math.tan(radians) * ((layout.bottom + slot.hitTop) / 2 - s.top);
  };
  const exposed = !showSummary && !sweeping && !raised && neighbour;
  const boundary = exposed && neighbour.index === hotIndex
    ? neighbour.liftX + side * layout.width * neighbour.liftScale / 2
    : exposed ? edge(neighbour) : 0;
  const hitWidth = exposed ? Math.min(slot.hitRight - slot.hitLeft, Math.max(1, Math.abs(boundary - edge(slot))))
    : slot.hitRight - slot.hitLeft;
  const hitLeft = exposed && (!desktop || spread || index > 0) ? Math.max(left, gutter, Math.min(right - hitWidth,
    (edge(slot) + boundary - hitWidth) / 2)) : slot.hitLeft;
  const style = {
    left: hitLeft, width: hitWidth,
    top: Math.max(0, slot.hitTop), height: layout.bottom - Math.max(0, slot.hitTop),
    zIndex: raised ? layout.slots.length + 2 : sweeping ? layout.slots.length - Math.abs(slot.index - position) : spread ? layout.slots.length - Math.abs(slot.index - hotIndex) : index + 1,
    "--face-x": `${rest.x - hitLeft}px`,
    "--face-y": `${rest.top - Math.max(0, slot.hitTop)}px`,
    "--face-width": `${layout.width}px`,
    "--face-height": `${layout.height}px`,
    "--shift-x": `${raised ? slot.liftX - rest.x + (offset?.x ?? 0) : (displaced ?? slot).x - rest.x}px`,
    "--shift-y": `${raised ? slot.liftTop - rest.top + (offset?.y ?? 0) : spread || sweeping ? slot.top - rest.top : hot ? -layout.engagedRise : 0}px`,
    "--angle": `${raised ? 0 : slot.angle}deg`,
    "--scale": raised ? slot.liftScale : 1,
  } as CSSProperties;

  return (
    <button
      ref={node => setButtonRef(entry.id, node)}
      type="button"
      tabIndex={slot.index === activeIndex ? 0 : -1}
      className={styles.slot}
      style={style}
      data-fan-entry={entry.id}
      data-playable={highlightPlayable && entry.playable || undefined}
      data-castable={highlightPlayable && entry.castable || undefined}
      aria-description={highlightPlayable && entry.castable ? "Castable now" : undefined}
      data-shoulder={spread && Math.abs(slot.index - hotIndex) === 1 || undefined}
      data-raised={raised || undefined}
      data-dragging={dragging || undefined}
      data-latched={chosen === entry.id || undefined}
      data-hand-choice={order >= 0 ? order + 1 : undefined}
      data-reordering={dragging && to !== undefined || undefined}
      aria-keyshortcuts={reorderable ? "Shift+ArrowLeft Shift+ArrowRight" : undefined}
      data-drop-ready={ready && to === undefined ? "true" : undefined}
      aria-pressed={selected}
      aria-label={[
        entry.name, entry.origin, spokenMana(entry.offeredCost ?? entry.manaCost ?? ""),
        entry.availability, `${slot.index + 1} of ${entriesCount}`,
      ].filter(Boolean).join(", ")}
      onKeyDown={event => onKeyDown(event, slot.index)}
      onFocus={() => onFocus(entry.id, slot.index)}
      onBlur={() => onBlur(entry.id)}
      onClick={event => {
        if (event.detail === 0) onKeyboardActivate(entry);
      }}
      onPointerDown={event => onPointerDown(event, entry, slot.index)}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerCancel}
      onLostPointerCapture={() => onLostPointerCapture(entry.id)}
    >
      <span className={styles.reflow} aria-hidden="true">
        <span className={styles.face} data-fan-face={entry.id}>
          {order >= 0 && <b className={styles.pickNumber}>{order + 1}</b>}
          {(entry.offered || entry.manaCost) && <span className={styles.faceTags}>
            {showSummary && entry.offered && <span className={styles.origin}>{entry.origin}</span>}
            {entry.offeredCost
              ? <span data-testid="card-offer-cost"><ManaText text={entry.offeredCost} className={styles.manaCost} /></span>
              : entry.manaCost && <ManaText text={entry.manaCost} className={styles.manaCost} />}
          </span>}
          {renderFace(entry)}
          {ready && <span className={styles.release} aria-hidden="true"
            data-above={layout.bottom - slot.liftTop - offset.y - layout.height * slot.liftScale < 30 * slot.liftScale || undefined}>
            {ready}
          </span>}
        </span>
      </span>
    </button>
  );
}
