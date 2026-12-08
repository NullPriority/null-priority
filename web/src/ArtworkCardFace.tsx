import { type CSSProperties, useId, useLayoutEffect, useRef } from "react";
import { ManaText } from "./ManaText";
import { proxyRulesText } from "./proxyRulesText";
import { artworkCropStyle, type ArtworkCrop, type ArtworkFrameSpec } from "./artwork-frame";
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
  layout_name?: string;
  related_faces?: ArtworkFace[];
  shared_print?: boolean;
  shared_rules?: readonly string[];
  manual_text_review?: boolean;
  artwork_kind?: "full_card";
  display_name?: string;
  crop?: ArtworkCrop;
};

export function ArtworkCardFace({ face, src, frameSpec, loading, onLoad, onError }: {
  face: ArtworkFace;
  src: string;
  frameSpec?: ArtworkFrameSpec;
  loading?: "eager" | "lazy";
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
        draggable={false} loading={loading} decoding="async" onLoad={onLoad} onError={onError} />
    </div>;
  }

  const color = face.colors.length === 1 ? face.colors[0] : face.colors.length > 1 ? "multi" : "neutral";
  const stats = face.power != null && face.toughness != null ? face.power + "/" + face.toughness : null;
  const title = face.display_name?.trim() || face.name;
  const named = title !== face.name;
  const rulesText = proxyRulesText(face.oracle_text, face.name, title);
  const continuous = Boolean(rulesText && frameSpec && frameSpec.rules !== "paper");
  const frameColors = frameSpec ? {
    "--frame-edge": frameSpec.edge, "--frame-metal": frameSpec.metal,
    "--frame-inlay": frameSpec.inlay, "--frame-paper": frameSpec.paper,
  } as CSSProperties : undefined;
  const sceneImage = <img className="artwork-card-scene-image" src={src} alt={"Alternate artwork for " + face.name}
    draggable={false} loading={loading} decoding="async" style={artworkCropStyle(face.crop)} onLoad={onLoad} onError={onError} />;
  if (face.layout_name === "Flip card" && face.shared_print && face.related_faces?.length === 1) {
    const parts = [face, ...face.related_faces].sort((first, second) => first.index - second.index);
    return <div className="artwork-card-face flip-print-preview" data-color={color} style={frameColors}
      aria-label={parts.map(part => part.name).join(" // ")} data-testid="artwork-card-face">
      {sceneImage}
      {parts.map(part => {
        const partTitle = part.display_name?.trim() || part.name;
        return <div key={part.index} className="flip-print-part" data-orientation={part.index === 0 ? "upright" : "inverted"}>
          <div className="flip-print-title"><strong>{partTitle}</strong>
            {part.index === 0 && part.mana_cost && <ManaText text={part.mana_cost} className="mana-cost" />}</div>
          <small>{part.type_line}</small>
          <div className="flip-print-rules"><ManaText text={proxyRulesText(part.oracle_text, part.name, partTitle)} /></div>
          {part.power != null && part.toughness != null && <strong className="flip-print-stats">{part.power}/{part.toughness}</strong>}
        </div>;
      })}
    </div>;
  }
  return <div className="artwork-card-face" ref={frame} data-color={color} data-named={named || undefined}
    data-frame-template={frameSpec?.template} data-rules-treatment={frameSpec?.rules} style={frameColors} data-testid="artwork-card-face">
    <div className="artwork-card-frame">
      <div className="artwork-card-nameplate">
        <div className="artwork-card-titles">
          <strong>{title}</strong>
        </div>
        {face.mana_cost && <ManaText text={face.mana_cost} className="mana-cost" />}
      </div>
      <div className="artwork-card-scene" data-continuous={continuous || undefined}>
        {face.crop ? <div className="artwork-card-crop">{sceneImage}</div> : sceneImage}
        <div className="artwork-card-illustration">
          {named && <small className="artwork-card-original" data-testid="artwork-card-original">{face.name}</small>}
        </div>
        <div className="artwork-card-type">{face.type_line}</div>
        {rulesText && <div ref={rules} className="artwork-card-rules" data-testid="artwork-card-rules">
          <div className="artwork-card-rules-copy"><ManaText text={rulesText} /></div>
        </div>}
      </div>
      <div className="artwork-card-footer">
        {face.count > 1 && <span>{"Face " + (face.index + 1) + " of " + face.count}</span>}
        <span className="artwork-card-stats">
          {stats && <strong aria-label={"Power and toughness " + stats}>{stats}</strong>}
          {face.loyalty != null && <strong>{face.loyalty} loyalty</strong>}
          {face.defense != null && <strong>{face.defense} defense</strong>}
        </span>
      </div>
    </div>
    {frameSpec && <EnamelOrnaments />}
  </div>;
}

function EnamelOrnaments() {
  const metal = useId();
  const glass = useId();
  const metalPaint = `url(#${metal})`;
  const glassPaint = `url(#${glass})`;
  const corner = "M2 127 C4.5 131 9 129.4 12.5 133.8 C8.3 132.5 7 134.7 6.6 137.1 C5.5 135.3 3 135.4 2 137.7 Z";
  return <svg className="artwork-enamel-ornaments" viewBox="0 0 100 140" preserveAspectRatio="none" aria-hidden="true">
    <defs>
      <linearGradient id={metal} x2="100%" y2="100%">
        <stop stopColor="var(--frame-metal)" /><stop offset=".36" stopColor="#76778c" />
        <stop offset=".59" stopColor="#fdf7ff" /><stop offset="1" stopColor="var(--frame-metal)" />
      </linearGradient>
      <radialGradient id={glass} cx="34%" cy="30%" r="73%">
        <stop stopColor="#ffeaf8" /><stop offset=".26" stopColor="var(--frame-inlay)" />
        <stop offset="1" stopColor="var(--frame-edge)" />
      </radialGradient>
    </defs>
    <rect x=".9" y=".9" width="98.2" height="138.2" rx="4.5" fill="none" stroke={metalPaint} strokeWidth=".64" />
    <path d="M3 12V7Q3 3 7 3H24M97 12V7Q97 3 93 3H76M3 128V133Q3 137 7 137H26M97 128V133Q97 137 93 137H74"
      fill="none" stroke={glassPaint} strokeWidth=".64" />
    <path d="M43.8 1.9 47 3.5 50 .6 53 3.5 56.2 1.9 54.5 6 45.5 6Z"
      fill="var(--frame-edge)" stroke={metalPaint} strokeWidth=".56" />
    <path d="M50 2.2 51.6 4.1 50 5.7 48.4 4.1Z" fill={glassPaint} stroke={metalPaint} strokeWidth=".25" />
    <path d={corner} fill={glassPaint} stroke={metalPaint} strokeWidth=".48" />
    <path d={corner} transform="translate(100 0) scale(-1 1)" fill={glassPaint} stroke={metalPaint} strokeWidth=".48" />
  </svg>;
}
