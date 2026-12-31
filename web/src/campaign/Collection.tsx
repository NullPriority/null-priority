import { useLayoutEffect, useId, useRef, useState, type ReactNode } from "react";
import { cardImageUrl } from "../cardSurface/cardSurfaceArtwork";
import { ManaText } from "../ManaText";
import { Icon } from "./CampaignIcons";
import type { CampaignCard } from "./presentation";
import type { Card, Role } from "./types";

export const roles: Record<Role, string> = {
  land: "Lands", ramp: "Ramp", draw: "Draw", interaction: "Interaction", reset: "Board wipes",
  protection: "Protection", threat: "Threats", commander: "Commander",
};

export function picture(card: Card): CampaignCard {
  return {
    oracleId: card.id, name: card.name, role: roles[card.role], typeLine: card.type_line,
    manaCost: card.mana_cost, rulesText: card.text, power: card.power ?? undefined,
    toughness: card.toughness ?? undefined, signature: card.tier === "signature",
    artUrl: cardImageUrl({ cid: card.id, n: card.name }, "normal", 0, { preview: true }),
  };
}

export function CardArt({ card, full = false, eager = false }: { card: Card; full?: boolean; eager?: boolean }) {
  const [failure, setFailure] = useState("");
  const url = cardImageUrl({ cid: card.id, n: card.name }, full ? "normal" : "art_crop", 0, { preview: true });
  return <span className={full ? "em-card-art em-card-print" : "em-card-art"} aria-hidden="true">
    {url && failure !== url
      ? <img key={url} src={url} alt="" loading={eager ? "eager" : "lazy"} decoding="async" onError={() => setFailure(url)} />
      : <Icon name="compass" size={48} />}
  </span>;
}

export function CardText({ card }: { card: Card }) {
  return <div className="em-card-text">
    <div className="em-row"><strong>{card.name}</strong><ManaText text={card.mana_cost} /></div>
    <small>{card.type_line}</small>
    {card.text && <p><ManaText text={card.text} /></p>}
    {card.power != null && card.toughness != null && <b>{card.power} / {card.toughness}</b>}
  </div>;
}

export function Dialog({ title, onClose, children, busy, wide }: {
  title: string; onClose: () => void; children: ReactNode; busy?: boolean; wide?: boolean;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const id = useId();
  useLayoutEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => node.close();
  }, []);
  return <dialog ref={dialog} aria-labelledby={id} className={wide ? "em-dialog em-wide" : "em-dialog"}
    onCancel={event => { if (event.target !== event.currentTarget) return; event.preventDefault(); event.stopPropagation(); if (!busy) onClose(); }}>
    <div className="em-row em-dialog-title">
      <h2 id={id}>{title}</h2>
      <button type="button" aria-label="Close" className="em-quiet" disabled={busy} onClick={onClose}><Icon name="close" /></button>
    </div>
    {children}
  </dialog>;
}

export function Inspect({ card, children, busy, onClose }: {
  card: Card; children?: ReactNode; busy?: boolean; onClose: () => void;
}) {
  return <Dialog title={card.name} busy={busy} onClose={onClose}>
    <div className="em-inspect"><CardArt card={card} full eager /><div className="em-stack">
      <CardText card={card} />{children}
    </div></div>
  </Dialog>;
}

export function CardLink({ card, children }: { card: Card; children?: ReactNode }) {
  const [open, setOpen] = useState(false);
  return <>
    <button type="button" className="em-card-link" onClick={() => setOpen(true)}
      aria-haspopup="dialog">{children ?? card.name}</button>
    {open && <Inspect card={card} onClose={() => setOpen(false)} />}
  </>;
}
