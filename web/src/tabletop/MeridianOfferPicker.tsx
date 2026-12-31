import { useEffect, useEffectEvent, useLayoutEffect, useRef, useState, type PointerEvent } from "react";
import { createPortal } from "react-dom";
import { CardArtworkThumbnail } from "../CardSurface";
import { ManaText } from "../ManaText";
import type { ProjectedView } from "../protocol";
import type { HandFanEntry } from "./selectHandFan";
import styles from "./meridianOfferRail.module.css";

type Gesture = { entry: HandFanEntry; pointer: number; x: number; y: number; drop: Props["onDrop"]; moved: boolean };
type Props = {
  enabled: boolean;
  groups: readonly { key: string; title: string; entries: readonly HandFanEntry[] }[];
  view: Pick<ProjectedView, "tokenArt">;
  onActivate: (entry: HandFanEntry) => void;
  onDrop: (entry: HandFanEntry, x: number, y: number) => boolean;
  close: () => void;
};

export function MeridianOfferPicker({ enabled, groups, view, onActivate, onDrop, close }: Props) {
  const dialog = useRef<HTMLDialogElement>(null);
  const gesture = useRef<Gesture>(undefined);
  const [drag, setDrag] = useState<Pick<Gesture, "entry" | "x" | "y">>();

  useLayoutEffect(() => {
    dialog.current?.showModal();
  }, []);

  useLayoutEffect(() => {
    const active = gesture.current;
    if (!active || (enabled && groups.some(group => group.entries.some(item =>
      item.id === active.entry.id && item.zone === active.entry.zone && item.playable)))) return;
    gesture.current = undefined;
    setDrag(undefined);
    if (!dialog.current?.open) dialog.current?.showModal();
  }, [groups, enabled]);

  const move = useEffectEvent((event: globalThis.PointerEvent) => {
    const active = gesture.current;
    if (!active || event.pointerId !== active.pointer
        || (!active.moved && Math.hypot(event.clientX - active.x, event.clientY - active.y) < 8)) return;
    if (!active.moved) {
      active.moved = true;
      dialog.current?.close();
    }
    event.preventDefault();
    setDrag({ entry: active.entry, x: event.clientX, y: event.clientY });
  });

  const finish = useEffectEvent((event: globalThis.PointerEvent) => {
    const active = gesture.current;
    if (!active || event.pointerId !== active.pointer) return;
    gesture.current = undefined;
    if (!active.moved) return;
    setDrag(undefined);
    if (event.type === "pointerup" && active.drop(active.entry, event.clientX, event.clientY)) close();
    else dialog.current?.showModal();
  });

  useEffect(() => {
    const onMove = (event: globalThis.PointerEvent) => move(event);
    const onFinish = (event: globalThis.PointerEvent) => finish(event);
    window.addEventListener("pointermove", onMove, { passive: false });
    window.addEventListener("pointerup", onFinish);
    window.addEventListener("pointercancel", onFinish);
    return () => {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onFinish);
      window.removeEventListener("pointercancel", onFinish);
    };
  }, []);

  function prepare(event: PointerEvent, entry: HandFanEntry) {
    if (!enabled || !entry.playable || event.button !== 0 || !event.isPrimary) return;
    gesture.current = { entry, pointer: event.pointerId, x: event.clientX, y: event.clientY, drop: onDrop, moved: false };
  }

  return <>
    <dialog ref={dialog} className={styles.picker} aria-label="Playable cards"
      onCancel={event => { event.preventDefault(); close(); }}>
      <header><h2>Playable cards</h2><button className="secondary-button" type="button" onClick={close}>Close</button></header>
      <div className={styles.pickerGroups}>
        {groups.map(group => <section key={group.key} aria-label={group.title}>
          <h3>{group.title}</h3>
          <div className={styles.pickerCards}>
            {group.entries.map(entry => <button type="button" key={entry.id} onPointerDown={event => prepare(event, entry)}
              data-playable={enabled && entry.playable || undefined}
              aria-description={!enabled || !entry.playable ? "Inspect only. No action available." : undefined}
              aria-label={entry.name} onClick={() => { close(); onActivate(entry); }}>
              <span className={styles.pickerPortrait}>
                <CardArtworkThumbnail value={entry.card} size="normal" view={view} className={styles.art} />
              </span>
              <span>{entry.name}</span>
              {entry.offeredCost && <ManaText text={entry.offeredCost} />}
            </button>)}
          </div>
        </section>)}
      </div>
    </dialog>
    {drag && createPortal(<div className={styles.draggedOffer} style={{ left: drag.x, top: drag.y }} aria-hidden="true">
      <span>{drag.entry.name}</span>
      <CardArtworkThumbnail value={drag.entry.card} size="normal" view={view} className={styles.art} />
    </div>, document.body)}
  </>;
}
