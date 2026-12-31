import { useLayoutEffect, useRef } from "react";
import { CardInspector, FloatingTablePreview, asList, asRecord, cardName } from "../../CardSurface";
import type { JsonValue } from "../../generated/protocol";
import type { ProjectedView } from "../../protocol";
import type { ActivationControls } from "./InlineActivation";
import "./pinned-permanent.css";

export function PinnedPermanent({ card, view, controls, close, source, pinned, locked, hoverAnchor }: {
  pinned: boolean; locked: boolean; hoverAnchor?: HTMLElement; card: JsonValue; view: ProjectedView; controls?: ActivationControls; close: () => void; source: string;
}) {
  const wasPinned = useRef(false);
  const dismissed = useRef(false);
  if (pinned) dismissed.current=false;
  else if (wasPinned.current) dismissed.current=true;
  wasPinned.current=pinned;
  const selector = CSS.escape(source);
  const attachedTo = asRecord(card).at;
  const host = typeof attachedTo === "string" ? Object.values(asRecord(view.state.players))
    .flatMap(seat => asList(asRecord(seat).bf)).find(item => asRecord(item).id === attachedTo) : undefined;
  const anchor = hoverAnchor ?? document.querySelector<HTMLElement>('[data-scene-key][data-card-ref="' + selector + '"]:not([data-zone-well])')
    ?? document.querySelector<HTMLElement>('[data-attachment-refs~="' + selector + '"]');
  useLayoutEffect(() => {
    if (!anchor || !pinned) return;
    const outside = (event: PointerEvent) => {
      const node = event.target;
      if (!(node instanceof Element) || node.closest(".permanent-inspection, [data-meridian-viewer], dialog, [data-card-ref]")) return;
      const rect = anchor.getBoundingClientRect();
      if (event.clientX >= rect.left && event.clientX <= rect.right && event.clientY >= rect.top && event.clientY <= rect.bottom) return;
      close();
    };
    document.addEventListener("pointerdown", outside, true);
    return () => document.removeEventListener("pointerdown", outside, true);
  }, [anchor, close, pinned]);
  if (!anchor || !anchor.isConnected || dismissed.current || (pinned && anchor.closest("[data-compact-table]"))) return null;
  return <FloatingTablePreview anchor={anchor} className="permanent-inspection" interactive={pinned || locked} pinned={pinned} fullPrint>
    <CardInspector value={card} view={view} activations={controls}
      pinnedPreview={pinned && <span className="permanent-pin">
        <button type="button" onClick={close} aria-label="Unpin card" title="Unpin this card">
          <svg aria-hidden="true" width="15" height="15" viewBox="0 0 24 24" fill="currentColor" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round">
            <path d="M14 3l7 7-3 1-5 5-1 4-8-8 4-1 5-5zM8 16l-6 6" />
          </svg>
          Pinned
        </button>
        <span className="pin-tip">Click outside or press <kbd>Esc</kbd></span>
        {host && <span className="pin-relation">Attached to <bdi>{cardName(host)}</bdi></span>}
      </span>}
      boardPrint showCurrentKeywords previewOnly />
  </FloatingTablePreview>;
}
