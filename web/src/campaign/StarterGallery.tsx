import { useState } from "react";
import { ManaText } from "../ManaText";
import { CardArt, CardLink, Dialog } from "./Collection";
import { Icon } from "./CampaignIcons";
import { counts } from "./deck";
import type { Card, Catalog, Starter } from "./types";

const colors: Record<string, string> = { W: "White", U: "Blue", B: "Black", R: "Red", G: "Green" };

export function colorNames(identity: string[]) {
  return Object.keys(colors).filter(color => identity.includes(color)).map(color => colors[color]).join(" / ") || "Colorless";
}

export function initialLeaders(catalog: Catalog): Starter[] {
  const ids = catalog.initial_starters ?? Object.keys(catalog.starters).filter(id => !catalog.allies?.[id]);
  return ids.map(id => catalog.starters[id]);
}

export function Identity({ card, short = false }: { card: Card; short?: boolean }) {
  const symbols = Object.keys(colors).filter(color => card.colors.includes(color));
  const label = colorNames(symbols);
  return <span className="em-identity" title={label}>
    <ManaText text={symbols.map(color => "{" + color + "}").join("") || "{C}"} />
    {!short && <span>{label}</span>}
  </span>;
}

export function AllyPreview({ catalog, starter }: { catalog: Catalog; starter: Starter }) {
  const [open, setOpen] = useState(false);
  const [inspect, setInspect] = useState<Starter | null>(null);
  const leader = catalog.cards[starter.deck.commander];
  if (leader.colors.length !== 1) return <p className="em-ally-hint">Start with both colors. This advanced route skips recruitment.</p>;
  const routes = Object.values(catalog.allies ?? {}).filter(ally => ally.origins.includes(starter.id)).map(ally => {
    const card = catalog.cards[ally.deck.commander];
    const added = colorNames(card.colors.filter(color => !leader.colors.includes(color)));
    return { ally, card, added };
  });
  if (!routes.length) return null;
  const name = leader.name.split(",")[0];
  return <>
    <p className="em-ally-hint">
      After two expeditions, add {routes.map(route => route.added.toLowerCase()).join(" or ")}.{" "}
      <button type="button" className="em-link" aria-haspopup="dialog" onClick={() => setOpen(true)}>
        Meet your allies <Icon name="arrow" size={14} />
      </button>
    </p>
    {open && <Dialog title={"Allies for " + name} onClose={() => setOpen(false)} wide>
      <p>After the second expedition, you can recruit one commander at {catalog.refuge} for free.
        Your original deck stays with {name}. You can switch leaders between duels.</p>
      <div className="em-deck-comparison em-ally-preview">
        {routes.map(({ ally, card, added }) => <article key={ally.id}>
          <CardArt card={card} eager />
          <div className="em-row"><span className="em-kicker">Add {added}</span><Identity card={card} /></div>
          <CardLink card={card} /><p>{ally.plan}</p>
          <button type="button" className="em-quiet" aria-haspopup="dialog" onClick={() => setInspect(ally)}>
            Explore {card.name.split(",")[0]}’s deck
          </button>
        </article>)}
      </div>
      <p className="em-hint">When you recruit, compare a gradual rebuild with the ally’s complete deck. You keep both when the rebuild is available.</p>
      {inspect && <StarterCards catalog={catalog} starter={inspect} onClose={() => setInspect(null)} />}
    </Dialog>}
  </>;
}

export function StarterCards({ catalog, starter, onClose }: { catalog: Catalog; starter: Starter; onClose: () => void }) {
  const commander = catalog.cards[starter.deck.commander];
  const deck = Object.entries(starter.deck.cards).sort(([a], [b]) => catalog.cards[a].name.localeCompare(catalog.cards[b].name));
  return <Dialog title={starter.name} onClose={onClose} wide>
    <div className="em-stack">
      <p>{starter.plan}</p>
      <div className="em-row"><h3>Commander</h3><CardLink card={commander} /></div>
      <p>Choose from {starter.reserves.length} reserve cards to customize this deck between duels.</p>
      <ul className="em-list-grid">{starter.reserves.map(id =>
        <li key={id}><CardLink card={catalog.cards[id]} /></li>)}</ul>
      <details><summary>Review the 99 cards in your library</summary>
        <ul className="em-list-grid">{deck.map(([id, count]) =>
          <li key={id}>{count} × <CardLink card={catalog.cards[id]} /></li>)}</ul>
      </details>
    </div>
  </Dialog>;
}

export function StarterGallery({ catalog, chosen, onSelect, busy }: {
  catalog: Catalog; chosen: Starter; onSelect: (id: string) => void; busy: boolean;
}) {
  const [compare, setCompare] = useState(false);
  const starters = initialLeaders(catalog);
  return <section className="em-selection">
    <div className="em-row">
      <h2 id="commander-prompt">Choose your commander</h2>
      <button className="em-link" type="button" aria-haspopup="dialog" onClick={() => setCompare(true)}>
        <Icon name="swap" size={17} /> Compare decks
      </button>
    </div>
    <div className="em-commanders" role="group" aria-labelledby="commander-prompt">
      {starters.map(starter => {
        const card = catalog.cards[starter.deck.commander];
        const selected = chosen.id === starter.id;
        return <button key={starter.id} className="em-starter" type="button" aria-pressed={selected}
          aria-label={card.name} aria-describedby={"starter-" + starter.id} disabled={busy} onClick={() => onSelect(starter.id)}>
          <CardArt card={card} eager />
          {card.colors.length > 1 && <span className="em-advanced">Advanced</span>}
          {selected && <span className="em-starter-seal"><Icon name="shield" size={21} /></span>}
          <span className="em-starter-info" id={"starter-" + starter.id}>
            <strong>{card.name.split(",")[0]}</strong>
            <span>{starter.archetype ?? starter.name}</span>
            <Identity card={card} short />
          </span>
        </button>;
      })}
    </div>
    {compare && <Dialog title="Compare starter decks" wide onClose={() => setCompare(false)}>
      <p>Each commander comes with a complete 100-card deck. Role counts describe the 99 cards in its library.</p>
      <div className="em-deck-comparison">
        {starters.map(starter => {
          const card = catalog.cards[starter.deck.commander];
          const tally = counts(catalog, starter.deck);
          return <article key={starter.id}>
            <div className="em-row"><CardLink card={card} /><Identity card={card} short /></div>
            <p>{starter.plan}</p>
            <dl>
              <div><dt>Lands</dt><dd>{tally.land ?? 0}</dd></div>
              <div><dt>Ramp</dt><dd>{tally.ramp ?? 0}</dd></div>
              <div><dt>Draw</dt><dd>{tally.draw ?? 0}</dd></div>
              <div><dt>Interaction</dt><dd>{tally.interaction ?? 0}</dd></div>
            </dl>
            <button type="button" className="em-quiet" disabled={busy} aria-pressed={chosen.id === starter.id}
              onClick={() => { onSelect(starter.id); setCompare(false); }}>Choose {card.name.split(",")[0]}</button>
          </article>;
        })}
      </div>
    </Dialog>}
  </section>;
}
