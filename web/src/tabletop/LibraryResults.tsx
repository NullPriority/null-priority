import { memo, useLayoutEffect, useState, useRef, type KeyboardEvent, type ReactNode } from "react";
import { CardArtworkThumbnail, CardInspector } from "../CardSurface";
import type { JsonValue } from "../generated/protocol";
import type { ProjectedView } from "../protocol";
import { fitLibrary } from "./libraryFit";

type Item = {
  ref: string;
  label: string;
  card: JsonValue | undefined;
  copy: string;
  description: string;
  available: boolean;
};

// This is a view of a single already-issued search. It has no knowledge
// of other library cards or the order of the underlying library.
const Print = memo(CardArtworkThumbnail);
export function LibraryResults({
  items,
  view,
  mode,
  field,
  selected,
  max,
  onInspect,
  onEnd,
  onPick,
  preview,
  onNavigate,
  focusKey,
  jump,
  empty,
  tools,
  showPreview,
  choices,
  wide,
}: {
  items: Item[];
  view: ProjectedView;
  mode: "list" | "cards";
  field: string;
  selected: string[];
  max: number;
  onInspect: (ref: string, card: JsonValue | undefined, available: boolean, tile: HTMLElement) => void;
  onEnd: (tile: HTMLElement) => void;
  onPick: (ref: string) => void;
  preview?: JsonValue;
  onNavigate: (event: KeyboardEvent<HTMLButtonElement>) => void;
  focusKey: string;
  jump: { ref: string; nonce: number } | null;
  empty: ReactNode;
  tools: ReactNode;
  showPreview: boolean;
  choices: number;
  wide: boolean;
}) {
  const track = useRef<HTMLDivElement>(null);
  const previous = useRef<string | undefined>(undefined);
  const requested = useRef<number>(0);
  const [destination, setDestination] = useState<{ key: string; ref: string }>();
  const total = items.length;
  const labels = JSON.stringify(items.map(({ label, copy }) => [label, copy]));
  const candidate =
    items.find((row) => row.available && selected.includes(row.ref)) ?? items.find((row) => row.available);
  useLayoutEffect(() => {
    const grid = track.current;
    if (!grid) return;
    const resize = () => {
      if (!grid.clientHeight || !grid.clientWidth) return;
      const style = getComputedStyle(grid);
      const width = grid.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight);
      const height = grid.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom);
      const size = fitLibrary(total, width, height, parseFloat(style.gap) || 4, parseFloat(style.fontSize), mode);
      grid.style.setProperty("--result-columns", String(size.columns));
      grid.style.setProperty("--result-height", size.height + "px");
      // Browser intrinsic button heights can ignore a wrapped label. Read all
      // text bounds after sizing the columns, then update tracks in one pass.
      // One long name expands only the row containing that name.
      const heights = Array<number>(Math.ceil(total / size.columns)).fill(size.height);
      const print = mode === "cards" ? Math.max(45, size.height - 2.35 * parseFloat(style.fontSize) - 9) : 0;
      grid.querySelectorAll<HTMLElement>(".np-result-label").forEach((label, i) => {
        const row = Math.floor(i / size.columns);
        const needed = label.scrollHeight + (mode === "cards" ? print + 11 : 6);
        heights[row] = Math.max(heights[row], Math.ceil(needed));
      });
      grid.style.gridTemplateRows = heights.map(h => h+"px").join(" ");
      const focus = grid.ownerDocument.activeElement;
      if (focus instanceof HTMLElement && grid.contains(focus))
        focus.scrollIntoView({ block: "nearest", inline: "nearest" });
    };
    const observer = new ResizeObserver(resize);
    observer.observe(grid);
    resize();
    const fonts = grid.ownerDocument.fonts;
    fonts?.addEventListener("loadingdone", resize);
    return () => {
      observer.disconnect();
      fonts?.removeEventListener("loadingdone", resize);
    };
  }, [total, mode, showPreview, wide, labels]);
  useLayoutEffect(() => {
    const grid = track.current;
    if (!grid) return;
    if (previous.current !== focusKey) {
      grid.scrollTop = 0;
      previous.current = focusKey;
    }
    if (jump && jump.nonce !== requested.current) {
      const button = Array.from(grid.querySelectorAll<HTMLButtonElement>("[data-result]")).find(
        (b) => b.dataset.result === jump.ref,
      );
      if (button && !button.disabled) {
        requested.current = jump.nonce;
        button.focus({ preventScroll: true });
        button.scrollIntoView({ block: "center", inline: "nearest" });
      }
    }
  }, [focusKey, jump, total, showPreview]);
  const stop =
    destination?.key === focusKey &&
    items.some(
      (r) =>
        r.ref === destination.ref &&
        r.available &&
        (max === 1 || selected.includes(r.ref) || selected.length < max),
    )
      ? destination.ref
      : candidate?.ref;
  return (
    <>
      <div
        className="np-library-body"
        data-inspecting={showPreview || undefined}
        data-full-width={wide || undefined}
        data-few={(mode === "list" && total <= 2) || undefined}
      >
        <div role="group" aria-label="Search results" className="np-library-list">
          <div ref={track} className="card-choice-options" data-grid-mode={mode} data-choices={choices}>
            {items.map(({ ref, label, copy, card, description, available }) => {
              const active = selected.includes(ref);
              const blocked = !active && (!available || max === 0 || (max !== 1 && selected.length >= max));
              return (
                <button
                  key={ref}
                  type="button"
                  className="card-choice-button"
                  data-testid={"choice-" + field + "-" + ref}
                  data-result={ref}
                  aria-label={description}
                  title={description}
                  disabled={blocked}
                  aria-pressed={active}
                  tabIndex={ref === stop ? 0 : -1}
                  onMouseEnter={(e) => onInspect(ref, card, available, e.currentTarget)}
                  onMouseLeave={(e) => onEnd(e.currentTarget)}
                  onFocus={(e) => {
                    setDestination({ key: focusKey, ref });
                    onInspect(ref, card, available, e.currentTarget);
                  }}
                  onBlur={(e) => onEnd(e.currentTarget)}
                  onKeyDown={onNavigate}
                  onClick={(e) => {
                    onInspect(ref, card, available, e.currentTarget);
                    onPick(ref);
                  }}
                >
                  <span className="np-result-print" aria-hidden="true">
                    {card && <Print value={card} view={view} size={mode === "cards" ? "normal" : "small"} />}
                  </span>
                  <span className="np-result-label">
                    {label}
                    {copy && <small>{copy}</small>}
                  </span>
                  {active && (
                    <span className="np-result-check" aria-hidden="true">
                      ✓
                    </span>
                  )}
                </button>
              );
            })}
            {!items.length && empty}
          </div>
        </div>
        {preview && (
          <section className="card-choice-preview" aria-label="Card preview" tabIndex={0}>
            <CardInspector
              value={preview}
              view={view}
              imageSize="normal"
              showCurrentKeywords
              foldRepeatedKeywords
            />
          </section>
        )}
      </div>
      {tools}
    </>
  );
}
