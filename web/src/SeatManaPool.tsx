import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import type { JsonValue, ManaColor, PublicManaLot } from "./generated/protocol";
import { ManaText } from "./ManaText";
import {
  buildSeatManaPoolSummary,
  type ManaPoolColorGroup,
} from "./seatManaPoolModel";
import styles from "./SeatManaPool.module.css";

let dismissActiveManaPopover: (() => void) | null = null;

function ManaBreakdownPopover({
  id,
  seat,
  group,
  anchor,
}: {
  id: string;
  seat: string;
  group: ManaPoolColorGroup;
  anchor: HTMLElement;
}) {
  const panelRef = useRef<HTMLElement>(null);
  const doc = anchor.ownerDocument;
  const host = anchor.closest("dialog[open]") ?? doc.body;

  useLayoutEffect(() => {
    const node = panelRef.current;
    const win = doc.defaultView;
    if (!node || !win) return;

    const place = () => {
      const target = anchor.getBoundingClientRect();
      const box = node.getBoundingClientRect();
      const pad = 8;
      const gap = 8;
      const maxLeft = Math.max(pad, win.innerWidth - box.width - pad);
      const left = Math.min(Math.max(pad, target.left), maxLeft);
      const belowTop = target.bottom + gap;
      const aboveTop = target.top - box.height - gap;
      const fitsBelow = belowTop + box.height <= win.innerHeight - pad;
      const fitsAbove = aboveTop >= pad;
      let top: number;
      if (fitsBelow) {
        top = belowTop;
      } else if (fitsAbove) {
        top = aboveTop;
      } else {
        top = Math.min(Math.max(pad, belowTop), Math.max(pad, win.innerHeight - box.height - pad));
      }
      node.style.left = `${Math.round(left)}px`;
      node.style.top = `${Math.round(top)}px`;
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
  }, [anchor, doc]);

  const titleName = group.colorName[0].toUpperCase() + group.colorName.slice(1);

  return createPortal(
    <aside
      ref={panelRef}
      id={id}
      role="tooltip"
      className={styles.popover}
      data-seat-mana-popover={seat}
      data-mana-color={group.color}
    >
      <div className={styles.popoverHeader}>
        <span className={styles.popoverTitle}>
          <ManaText text={`{${group.color}}`} />
          <span>{titleName} mana</span>
        </span>
        <span className={styles.popoverTotal}>
          {group.amount} total · Seat {seat}
        </span>
      </div>
      <ul className={styles.bucketList}>
        {group.buckets.map((bucket, index) => (
          <li
            key={`${bucket.retention}-${bucket.restrictionLabel ?? "none"}-${bucket.snow ? "s" : ""}-${bucket.treasure ? "t" : ""}-${index}`}
            className={styles.bucketRow}
            data-mana-bucket-retention={bucket.retention}
          >
            <span className={styles.bucketQty}>
              <span>{bucket.amount}</span>
              <ManaText text={`{${bucket.color}}`} />
            </span>
            <span className={styles.bucketBody}>
              <span
                className={styles.bucketRestriction}
                data-unrestricted={bucket.restrictionLabel === null || undefined}
              >
                {bucket.restrictionLabel ?? "Unrestricted"}
              </span>
              {(bucket.snow || bucket.treasure) && (
                <span className={styles.traitRow}>
                  {bucket.snow && (
                    <span className={styles.traitChip} data-trait="snow">
                      Snow
                    </span>
                  )}
                  {bucket.treasure && (
                    <span className={styles.traitChip} data-trait="treasure">
                      Treasure
                    </span>
                  )}
                </span>
              )}
            </span>
            <span className={styles.retentionTag} data-retention={bucket.retention}>
              {bucket.retentionLabel}
            </span>
          </li>
        ))}
      </ul>
    </aside>,
    host,
  );
}

export function SeatManaPool({
  seat,
  pool,
  detail,
  compact = false,
}: {
  seat: string;
  pool: JsonValue | undefined;
  detail?: readonly PublicManaLot[];
  compact?: boolean;
}) {
  const [active, setActive] = useState<{ color: ManaColor; node: HTMLElement } | null>(null);
  const popoverId = useId();
  const closeSelf = useRef<() => void>(() => {});
  closeSelf.current = () => setActive(null);

  useEffect(() => {
    return () => {
      if (dismissActiveManaPopover === closeSelf.current) {
        dismissActiveManaPopover = null;
      }
    };
  }, []);

  const openColor = (color: ManaColor, node: HTMLElement) => {
    if (dismissActiveManaPopover && dismissActiveManaPopover !== closeSelf.current) {
      dismissActiveManaPopover();
    }
    dismissActiveManaPopover = closeSelf.current;
    setActive({ color, node });
  };

  const closeColor = (color: ManaColor) => {
    setActive((current) => {
      if (current?.color !== color) return current;
      if (dismissActiveManaPopover === closeSelf.current) {
        dismissActiveManaPopover = null;
      }
      return null;
    });
  };

  const summary = buildSeatManaPoolSummary(seat, pool, detail);
  if (!summary) return null;

  const activeGroup = active
    ? summary.colors.find((group) => group.color === active.color) ?? null
    : null;
  const hasRetained = summary.colors.some((group) => group.hasNonStepRetention);
  const hasRestricted = summary.colors.some((group) => group.hasRestriction);

  return (
    <span
      className={`seat-mana-pool ${styles.pool}${compact ? ` compact ${styles.compact}` : ""}${hasRetained ? " retained" : ""}`}
      role="group"
      data-seat-mana-pool={seat}
      data-retained={hasRetained || undefined}
      data-restricted={hasRestricted || undefined}
      aria-label={summary.ariaLabel}
    >
      {summary.colors.map((group) => {
        const indicatorKind =
          group.hasRestriction && group.hasNonStepRetention
            ? "both"
            : group.hasRestriction
              ? "restricted"
              : "retained";
        const isOpen = activeGroup?.color === group.color;
        return (
          <span
            key={group.color}
            className={`mana-pool-amount ${styles.colorPill}`}
            role="group"
            tabIndex={0}
            data-mana-color={group.color}
            data-restricted={group.hasRestriction || undefined}
            data-retained={group.hasNonStepRetention || undefined}
            aria-label={group.ariaLabel}
            aria-describedby={isOpen ? popoverId : undefined}
            onPointerEnter={(event) => openColor(group.color, event.currentTarget)}
            onPointerLeave={(event) => {
              if (!event.currentTarget.matches(":focus-visible")) {
                closeColor(group.color);
              }
            }}
            onFocus={(event) => openColor(group.color, event.currentTarget)}
            onBlur={() => closeColor(group.color)}
            onKeyDown={(event) => {
              if (event.key === "Escape" && isOpen) {
                event.preventDefault();
                event.stopPropagation();
                closeColor(group.color);
              }
            }}
          >
            <ManaText text={`{${group.color}}`} />
            <b>{group.amount}</b>
            {group.needsIndicator && (
              <span
                className={styles.indicator}
                data-mana-indicator={indicatorKind}
                data-kind={indicatorKind}
                aria-hidden="true"
              />
            )}
          </span>
        );
      })}
      {active && activeGroup && (
        <ManaBreakdownPopover
          id={popoverId}
          seat={seat}
          group={activeGroup}
          anchor={active.node}
        />
      )}
    </span>
  );
}
