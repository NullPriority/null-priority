import { useLayoutEffect } from "react";
import { CardInspector, FloatingTablePreview } from "../../CardSurface";
import type { JsonValue } from "../../generated/protocol";
import type { ProjectedView } from "../../protocol";
import type { ActivationControls } from "./InlineActivation";
import "./pinned-permanent.css";

export function PinnedPermanent({ card, view, controls, close, source }: {
  card: JsonValue; view: ProjectedView; controls?: ActivationControls; close: () => void; source: string;
}) {
  const anchor = document.querySelector<HTMLElement>('[data-scene-key][data-card-ref="' + CSS.escape(source) + '"]:not([data-zone-well])');
  useLayoutEffect(() => {
    if (!anchor || !controls?.rows.length) return;
    const outside = (event: PointerEvent) => {
      const node = event.target;
      if (!(node instanceof Element) || node.closest(".permanent-inspection, [data-meridian-viewer], dialog, [data-card-ref]")) return;
      close();
    };
    document.addEventListener("pointerdown", outside, true);
    return () => document.removeEventListener("pointerdown", outside, true);
  }, [anchor, close, controls?.rows.length]);
  if (!anchor || !controls?.rows.length || anchor.closest("[data-compact-table]")) return null;
  return <FloatingTablePreview anchor={anchor} className="permanent-inspection" interactive fullPrint>
    <CardInspector value={card} view={view} activations={controls} pinnedPreview
      boardPrint showCurrentKeywords previewOnly />
    <button type="button" aria-label="Close pinned abilities" className="dismiss-permanent" onClick={close}>×</button>
  </FloatingTablePreview>;
}
