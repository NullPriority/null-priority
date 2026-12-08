import { useState } from "react";

const zones = {
  leftUpper: { title: "Left rail, upper", x: 0, y: .14, width: .24, height: .34 },
  leftLower: { title: "Left rail, lower", x: 0, y: .43, width: .24, height: .35 },
  rightUpper: { title: "Right rail, upper", x: .76, y: .14, width: .24, height: .34 },
  rightLower: { title: "Right rail, lower", x: .76, y: .43, width: .24, height: .35 },
  header: { title: "Title and mana", x: 0, y: 0, width: 1, height: .18 },
  rules: { title: "Rules panel and stats", x: 0, y: .71, width: 1, height: .27 },
  trim: { title: "Bottom trim", x: 0, y: .92, width: 1, height: .08 },
} as const;

export function ArtworkEdgeInspector({ src }: { src: string }) {
  const [zone, setZone] = useState<keyof typeof zones>("leftUpper");
  const [ratio, setRatio] = useState(63 / 88);
  const selection = zones[zone];

  return <details className="artwork-edge-inspector">
    <summary>Inspect seams and trim</summary>
    <label>Card section<select value={zone} onChange={(event) => setZone(event.target.value as keyof typeof zones)}>
      {Object.entries(zones).map(([key, { title }]) => <option key={key} value={key}>{title}</option>)}
    </select></label>
    <div className="artwork-edge-image" style={{
      aspectRatio: ratio * selection.width / selection.height,
      maxWidth: selection.width < .5 ? "13rem" : undefined,
    }}>
      <img src={src} alt={selection.title + " detail"} loading="lazy"
        onLoad={(event) => {
          const image = event.currentTarget;
          if (image.naturalHeight) setRatio(image.naturalWidth / image.naturalHeight);
        }}
        style={{ width: 100 / selection.width + "%", height: 100 / selection.height + "%",
          left: -selection.x / selection.width * 100 + "%", top: -selection.y / selection.height * 100 + "%" }} />
    </div>
  </details>;
}
