import { useState } from "react";
import { Icon } from "./CampaignIcons";
import { CardArt, CardLink, picture, roles } from "./Collection";
import { names } from "./Encounter";
import { PackReveal } from "./PackReveal";
import type { Catalog, Controls, Pack, Receipt } from "./types";
import "./rewards.css";

const outcomes = { win: "Victory", loss: "Defeat", draw: "Draw", surrender: "Surrender" };

export function Result({ result, catalog, onDismiss }: {
  result: Receipt; catalog: Catalog; onDismiss?: () => void;
}) {
  return <div className="em-result em-row" data-win={result.outcome === "win"}>
    <div>
      <strong>{outcomes[result.outcome]} · {result.title}</strong>
      {result.kind === "practice" ? <p>Practice complete. No changes to the frontier or collection.</p> :
        <p>{result.gold > 0 ? "+" + result.gold + " gold" : "No gold awarded"}
          {result.packs.length > 0 && " · " + result.packs.length + (result.packs.length === 1 ? " pack" : " packs")}
          {result.assisted && " · Assisted siege"}</p>}
      {result.changes.map(change => <p key={change.town}>
        {catalog.towns[change.town].name} {change.occupied
          ? "fell. Three cards reinforce the boss." : "is free. Three enemy upgrades removed."}
      </p>)}
    </div>
    {onDismiss && <button type="button" className="em-quiet" aria-label="Dismiss result" onClick={onDismiss}><Icon name="close" size={17} /></button>}
  </div>;
}

type Props = Controls & { onEdit: (ids: string[]) => void; onMap: () => void };

function Pending({ state, catalog, busy, apply, onEdit }: Props) {
  const offer = state.pending!;
  const [selected, select] = useState<string[]>([]);
  async function claim(edit: boolean) {
    const result = await apply({ op: "claim", id: offer.id, cards: selected });
    if (result && edit) onEdit(selected);
  }
  return <section className="em-panel em-stack">
    <span className="em-kicker">{offer.kind === "liberation" ? "Liberation reward" : "Signature reward"}</span>
    <div className="em-row"><h2>Choose {offer.count === 1 ? "a card" : offer.count + " cards"}</h2>
      <span aria-live="polite">{selected.length} of {offer.count} chosen</span></div>
    <div className="em-offer">{offer.options.map(id => {
      const card = catalog.cards[id];
      const active = selected.includes(id);
      const excess = card.limit !== null && (state.collection[id] ?? 0) >= card.limit;
      return <article key={id} data-selected={active}>
        <button type="button" aria-pressed={active} disabled={busy || (!active && selected.length >= offer.count)}
          aria-label={"Select " + card.name} onClick={() => select(active ? selected.filter(k => k !== id) : [...selected, id])}>
          <CardArt card={card} /><strong>{card.name}</strong>
          <small>{roles[card.role]} · {active && "Selected · "}{excess ? "Excess copy · +10 gold" : state.collection[id] ? "Extra copy" : "New"}</small>
        </button>
        <CardLink card={card}>Inspect card</CardLink>
      </article>;
    })}</div>
    <div className="em-actions">
      <button className="em-quiet" type="button" disabled={busy || selected.length !== offer.count}
        onClick={() => void claim(false)}>Claim cards</button>
      <button className="em-primary" type="button" disabled={busy || selected.length !== offer.count}
        onClick={() => void claim(true)}>Claim &amp; edit deck</button>
    </div>
  </section>;
}

function title(pack: Pack) {
  return pack.kind === "boss" ? "Spoils of the siege"
    : pack.kind === "defense" ? "Defender’s pack" : names[pack.kind] + " · " + pack.focus;
}

export function Rewards(props: Props) {
  const { catalog, state, apply, busy, onEdit, onMap } = props;
  const [replay, setReplay] = useState<string>();
  const active = state.packs.find(pack => pack.id === replay) ?? state.packs.find(pack => !pack.presented);
  const recent = state.last_result;
  const claimed = Object.values(state.claimed).flat();
  async function finish(pack: Pack, edit: boolean) {
    if (!pack.presented && !await apply({ op: "present", id: pack.id })) return;
    setReplay(undefined);
    if (edit) onEdit(pack.cards.filter(grant => grant.compatible && !grant.converted).map(grant => grant.id));
  }
  return <div className="em-stack">
    {recent && <Result catalog={catalog} result={recent} />}
    {active && <>
      {active.shortfall > 0 && <p className="em-hint">The compatible pool ran short by {active.shortfall}.
        You received a commemorative seal{active.seal ? " · " + active.seal : ""} alongside these five cards.</p>}
      <PackReveal busy={busy} replay={active.presented} pack={{
        id: active.id, title: title(active), boss: active.kind === "boss",
        theme: catalog.towns[state.history.find(row => row.packs.includes(active.id))?.town ?? ""]?.id,
        cards: active.cards.map(grant => ({ ...picture(catalog.cards[grant.id]), new: grant.new,
          compatible: grant.compatible, converted: grant.converted })),
      }} onContinue={() => void finish(active, false)} onEditDeck={() => void finish(active, true)} />
    </>}
    {state.pending && <Pending {...props} key={state.pending.id} />}
    <div className="em-scout">
      <section className="em-panel em-stack">
        <h2>Pack archive</h2>
        {!state.packs.length ? <p>Earn your first pack by winning a defense or a supply expedition.</p> :
          <p>Reopen any pack to review its cards. Cards and duplicate gold are granted once.</p>}
        {state.packs.map((pack, index) => <div key={pack.id} className="em-row em-archive-row">
          <div><b>{index + 1}. {title(pack)}</b><p>{pack.cards.filter(grant => grant.new).length} new · {pack.cards.reduce((n, grant) => n + grant.converted, 0)} duplicate gold</p></div>
          <button type="button" className="em-quiet" disabled={busy || active?.id === pack.id}
            onClick={() => { setReplay(pack.id); window.scrollTo({ top: 0 }); }}>{pack.presented ? "Replay opening" : "View pack"}</button>
        </div>)}
        {!!claimed.length && <><h3>Cards chosen</h3><div className="em-inline">{claimed.map((grant, i) =>
          <span key={i}><CardLink card={catalog.cards[grant.id]} />{grant.converted > 0 && " · +" + grant.converted + " gold"}</span>)}</div></>}
        <button type="button" className="em-primary" disabled={busy} onClick={onMap}>Return to frontier <Icon name="arrow" /></button>
      </section>
      <section className="em-panel em-stack">
        <h2>Expedition journal</h2>
        {!state.history.length && <p>Each expedition records the consequences of your choice here.</p>}
        {[...state.history].reverse().map(row => <Result key={row.id} result={row} catalog={catalog} />)}
      </section>
    </div>
  </div>;
}
