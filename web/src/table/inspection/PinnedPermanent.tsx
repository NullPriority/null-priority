import { useLayoutEffect, useRef } from "react";
import { CardInspector, FloatingTablePreview } from "../../CardSurface";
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
  const anchor = hoverAnchor ?? document.querySelector<HTMLElement>('[data-scene-key][data-card-ref="' + CSS.escape(source) + '"]:not([data-zone-well])');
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
    <CardInspector value={card} view={view} activations={controls} pinnedPreview={pinned}
      boardPrint showCurrentKeywords previewOnly />
    {pinned && <button type="button" aria-label="Close pinned abilities" className="dismiss-permanent" onClick={close}>×</button>}
  </FloatingTablePreview>;
}
