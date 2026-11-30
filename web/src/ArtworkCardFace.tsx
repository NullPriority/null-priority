import { useLayoutEffect, useRef } from "react";
import { ManaText } from "./ManaText";
import "./artwork-card-face.css";

export type ArtworkFace = {
  name: string;
  mana_cost: string;
  type_line: string;
  oracle_text: string;
  colors: string[];
  power: string | null;
  toughness: string | null;
  loyalty: string | null;
  defense: string | null;
  index: number;
  count: number;
  artwork_kind?: "full_card";
  display_name?: string;
};

export function ArtworkCardFace({ face, src, onLoad, onError }: {
  face: ArtworkFace;
  src: string;
  onLoad?: () => void;
  onError?: () => void;
}) {
  const frame = useRef<HTMLDivElement>(null);
  const rules = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const card = frame.current;
    const text = rules.current;
    if (!card || !text) return;

    function fitRules() {
      if (!text || !text.clientWidth) return;
      text.style.removeProperty("--artwork-rules-size");
      // Keep the largest type that fits the available rules box on this face.
      let size = 3.6;
      while (text.scrollHeight > text.clientHeight + 1 && size > 1.8) {
        size -= 0.15;
        text.style.setProperty("--artwork-rules-size", size.toFixed(2) + "cqi");
      }
    }

    fitRules();
    const measure = new ResizeObserver(fitRules);
    measure.observe(card);
    let current = true;
    void document.fonts.ready.then(() => { if (current) fitRules(); });
    return () => { current = false; measure.disconnect(); };
  }, [face]);

  if (face.artwork_kind === "full_card") {
    return <div className="artwork-card-face" data-kind="full_card" data-testid="artwork-card-face">
      <img className="artwork-card-portrait" src={src} alt={"Complete card for " + (face.display_name ? face.display_name + " (" + face.name + ")" : face.name)}
        draggable={false} onLoad={onLoad} onError={onError} />
    </div>;
  }

  const color = face.colors.length === 1 ? face.colors[0] : face.colors.length > 1 ? "multi" : "neutral";
  const stats = face.power != null && face.toughness != null ? face.power + "/" + face.toughness : null;
  return <div className="artwork-card-face" ref={frame} data-color={color} data-testid="artwork-card-face">
    <div className="artwork-card-frame">
      <div className="artwork-card-nameplate">
        <div className="artwork-card-titles">
          <strong>{face.display_name ?? face.name}</strong>
          {face.display_name && <small>{face.name}</small>}
        </div>
        {face.mana_cost && <ManaText text={face.mana_cost} className="mana-cost" />}
      </div>
      <div className="artwork-card-illustration">
        <img src={src} alt={"Alternate artwork for " + face.name} draggable={false}
          onLoad={onLoad} onError={onError} />
      </div>
      <div className="artwork-card-type">{face.type_line}</div>
      {face.oracle_text && <div ref={rules} className="artwork-card-rules" data-testid="artwork-card-rules">
        <ManaText text={face.oracle_text} />
      </div>}
      <div className="artwork-card-footer">
        {face.count > 1 && <span>{"Face " + (face.index + 1) + " of " + face.count}</span>}
        <span className="artwork-card-stats">
          {stats && <strong aria-label={"Power and toughness " + stats}>{stats}</strong>}
          {face.loyalty != null && <strong>{face.loyalty} loyalty</strong>}
          {face.defense != null && <strong>{face.defense} defense</strong>}
        </span>
      </div>
    </div>
  </div>;
}
