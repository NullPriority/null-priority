import { useState, type ReactNode } from "react";
import { cardImageUrl, cardName, FloatingTablePreview } from "./CardSurface";
import type { JsonValue } from "./generated/protocol";

export function ActivityEventText({ text, cards, visibleCards, onInspect, previewOnHover = false }: {
  text: string;
  cards?: readonly JsonValue[];
  visibleCards?: ReadonlyMap<string, JsonValue>;
  onInspect: (card: JsonValue, wasPubliclyReferenced: boolean) => void;
  previewOnHover?: boolean;
}) {
  const [hover, setHover] = useState<{ anchor: HTMLElement; point: { x: number; y: number }; image: string }>();
  const recorded = new Map((cards ?? []).map((card) => [cardName(card), card]));
  const candidates = [...new Set([...recorded.keys(), ...(visibleCards?.keys() ?? [])])]
    .sort((a, b) => b.length - a.length);
  const matches: { index: number; name: string; card: JsonValue }[] = [];
  for (const name of candidates) {
    const card = recorded.get(name) ?? visibleCards?.get(name);
    if (!name || !card) continue;
    for (let index = text.indexOf(name); index >= 0; index = text.indexOf(name, index + name.length)) {
      const end = index + name.length;
      if (!/[\p{L}\p{N}]/u.test(text[index - 1] ?? "") && !/[\p{L}\p{N}]/u.test(text[end] ?? "")
        && !matches.some((match) => index < match.index + match.name.length && match.index < end)) {
        matches.push({ index, name, card });
      }
    }
  }
  matches.sort((a, b) => a.index - b.index);
  const parts: ReactNode[] = [];
  let cursor = 0;
  for (const { index, name, card } of matches) {
    parts.push(text.slice(cursor, index));
    const inspect = () => onInspect(card, recorded.has(name));
    parts.push(<button key={index} type="button" className="activity-card-link"
      onMouseEnter={(event) => {
        inspect();
        if (previewOnHover) {
          const image = cardImageUrl(card, "large");
          if (image) setHover({ anchor: event.currentTarget, point: { x: event.clientX, y: event.clientY }, image });
        }
      }}
      onMouseLeave={() => setHover(undefined)} onFocus={inspect} onClick={inspect}>{name}</button>);
    cursor = index + name.length;
  }
  parts.push(text.slice(cursor));
  return <>{parts}{previewOnHover && hover?.anchor.isConnected && (
    <FloatingTablePreview anchor={hover.anchor} point={hover.point}>
      <img className="activity-log-card-image" src={hover.image} alt="" onError={() => setHover(undefined)} />
    </FloatingTablePreview>
  )}</>;
}
