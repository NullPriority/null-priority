import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { ManaText } from "../ManaText";
import type { CampaignCard } from "./presentation";
import { campaignPrint, printUrl } from "./campaignPrint";
import "./CardInspect.css";

export function CardPrint({ card, large }: { card: CampaignCard; large?: boolean }) {
  const [failed, setFailed] = useState<string[]>([]);
  const urls = large ? [printUrl(card,"large"), printUrl(card)] : [printUrl(card)];
  const url = urls.find(src => src && !failed.includes(src));
  return <span className="ember-print" aria-hidden="true">
    <span className="ember-print-fallback" style={{ backgroundImage: 'url("' + campaignPrint(card) + '")' }} />
    {url && <img key={url} alt="" draggable={false} src={url} onError={() => setFailed(list => [...list,url])} />}
  </span>;
}

export function CardTags({ card }: { card: CampaignCard }) {
  return <span className="ember-tags">
    {card.signature && <span className="is-signature">Signature</span>}
    {card.converted ? <span className="is-gold">Duplicate · +{card.converted} gold</span>
      : card.new && <span className="is-new">New</span>}
    {card.compatible != null && <span>{card.compatible ? "Compatible" : "Other commander"}</span>}
  </span>;
}

export function CardInspect({ cards, index, onChoose, onClose }: {
  cards: readonly CampaignCard[];
  index: number;
  onChoose?: (index: number) => void;
  onClose: () => void;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const heading = useId();
  const card = cards[index];
  const step = (by: number) => onChoose?.((index + by + cards.length) % cards.length);

  useLayoutEffect(() => {
    const node = dialog.current!;
    const trigger = document.activeElement;
    node.showModal();
    return () => {
      node.close();
      if (trigger instanceof HTMLElement && trigger.isConnected) trigger.focus({ preventScroll: true });
    };
  }, []);
  useEffect(() => { dialog.current!.scrollTop = 0; }, [index]);

  return <dialog className="ember-inspect" ref={dialog} aria-labelledby={heading}
    onCancel={event => { event.preventDefault(); onClose(); }}
    onClick={event => { if (event.target === event.currentTarget) onClose(); }}
    onKeyDown={event => {
      if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
        event.preventDefault();
        step(event.key === "ArrowLeft" ? -1 : 1);
      }
    }}>
    <div>
      <header>
        <span>{cards.length === 1 ? "Commander" : (index + 1) + " of " + cards.length}</span>
        <button type="button" onClick={onClose}>Close</button>
      </header>
      <div className="ember-inspect-body">
        <CardPrint card={card} large />
        <div>
          <CardTags card={card} />
          <h3 id={heading} aria-live="polite">{card.name}</h3>
          <p><ManaText text={[card.manaCost, card.typeLine].filter(Boolean).join(" · ")} /></p>
          {card.rulesText && <p className="ember-rules"><ManaText text={card.rulesText} /></p>}
          {card.power != null && card.toughness != null && <p>{card.power}/{card.toughness}</p>}
          {card.role && <p>{card.role}</p>}
          {!!card.converted && <p>The extra copy became {card.converted} gold.</p>}
        </div>
      </div>
      {cards.length > 1 && <footer>
        <button type="button" onClick={() => step(-1)}>← Previous card</button>
        <button type="button" onClick={() => step(1)}>Next card →</button>
      </footer>}
    </div>
  </dialog>;
}
