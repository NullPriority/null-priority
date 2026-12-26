import { useState } from "react";
import type { ArtworkFace } from "../ArtworkCardFace";
import { cardImageUrl } from "../CardSurface";
import type { ArtworkCard } from "../deckArtworkWorkspace";
import { ManaText } from "../ManaText";
import { portraitReviewParts, printedPartRules } from "./model.ts";

export function CanonicalPortraitFields({ card }: { card: ArtworkFace }) {
  const shared = card.shared_rules ?? [];
  return <div aria-label="Printed card fields">
    {card.layout_name && <p><strong>{card.layout_name}</strong></p>}
    {portraitReviewParts(card).map((part) => <CanonicalFaceFields key={part.index} card={part}
      rules={printedPartRules(part, shared)} />)}
    {shared.length > 0 && <dl className="deck-artwork-canonical">
      <div><dt>Shared rules</dt><dd className="deck-artwork-canonical-rules"><ManaText text={shared.join("\n")} /></dd></div>
    </dl>}
  </div>;
}

function CanonicalFaceFields({ card, rules }: { card: ArtworkFace; rules: string }) {
  const stats = card.power != null && card.toughness != null ? card.power + "/" + card.toughness
    : card.loyalty != null ? card.loyalty + " loyalty" : card.defense != null ? card.defense + " defense" : null;
  return <dl className="deck-artwork-canonical">
    {card.display_name && <div><dt>Alternate title</dt><dd>{card.display_name}</dd></div>}
    <div><dt>Canonical name</dt><dd>{card.name}</dd></div>
    <div><dt>Mana cost</dt><dd>{card.mana_cost ? <ManaText text={card.mana_cost} /> : "None"}</dd></div>
    <div><dt>Type</dt><dd>{card.type_line}</dd></div>
    <div><dt>Rules text</dt><dd className="deck-artwork-canonical-rules">{rules ? <ManaText text={rules} /> : "None"}</dd></div>
    {stats && <div><dt>Printed stats</dt><dd>{stats}</dd></div>}
  </dl>;
}

export function OriginalCardPrinting({ name, face, oracle, printing }: {
  name: string;
  face: number;
  oracle: string;
  printing: ArtworkCard["printing"];
}) {
  const [failed, setFailed] = useState(false);
  const source = cardImageUrl({ n: name, cid: oracle, printing: printing ? { ...printing } : {} },
    "normal", face, { allowDefault: false });
  return <div>
    <strong>Original printing</strong>
    {source && !failed ? <img className="artwork-studio-original" src={source}
      alt={"Original printing of " + name} onError={() => setFailed(true)} /> :
      <div className="artwork-studio-original artwork-studio-original-unavailable">{name} · Image unavailable</div>}
  </div>;
}
