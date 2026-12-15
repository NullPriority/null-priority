import { useState, type ReactNode } from "react";
import { CardArtworkThumbnail, cardName, FloatingTablePreview } from "./CardSurface";
import type { JsonValue } from "./generated/protocol";

export function ActivityEventText({ text, cards, visibleCards, onInspect, previewOnHover = false, publicReader = false }: {
  text: string;
  cards?: readonly JsonValue[];
  visibleCards?: ReadonlyMap<string, JsonValue>;
  onInspect?: (card: JsonValue, wasPubliclyReferenced: boolean) => void;
  previewOnHover?: boolean;
  publicReader?: boolean;
}) {
  const [hover, setHover] = useState<{ anchor: HTMLElement; point?: { x: number; y: number }; index: number; name: string }>();
  const recorded = new Map<string, JsonValue>();
  const ambiguous = new Set<string>();
  for (const card of cards ?? []) {
    const name = cardName(card);
    if (publicReader && recorded.has(name)) ambiguous.add(name);
    recorded.set(name, card);
  }
  for (const name of ambiguous) recorded.delete(name);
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
    const inspect = () => onInspect?.(card, recorded.has(name));
    const preview = (anchor: HTMLElement, point?: { x: number; y: number }) => setHover({ anchor, point, index, name });
    parts.push(<button key={index} type="button" className="activity-card-link"
      onMouseEnter={(event) => {
        inspect();
        if (previewOnHover) preview(event.currentTarget, { x: event.clientX, y: event.clientY });
      }}
      onMouseLeave={() => setHover(undefined)} onBlur={publicReader ? () => setHover(undefined) : undefined}
      onFocus={event => publicReader ? preview(event.currentTarget) : inspect()}
      onClick={event => publicReader ? preview(event.currentTarget) : inspect()}>{name}</button>);
    cursor = index + name.length;
  }
  parts.push(text.slice(cursor));
  const previewCard = hover && matches.find(match => match.index === hover.index && match.name === hover.name)?.card;
  return <>{parts}{previewOnHover && previewCard && hover?.anchor.isConnected && (
    <FloatingTablePreview anchor={hover.anchor} point={hover.point}>
      {publicReader && <small>At event</small>}
      <CardArtworkThumbnail value={previewCard} className="activity-log-card-image" size="large" />
    </FloatingTablePreview>
  )}</>;
}
