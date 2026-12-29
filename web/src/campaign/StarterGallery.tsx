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

export function StarterCards({ catalog, starter, onClose }: { catalog: Catalog; starter: Starter; onClose: () => void }) {
  const commander = catalog.cards[starter.deck.commander];
  const deck = Object.entries(starter.deck.cards).sort(([a], [b]) => catalog.cards[a].name.localeCompare(catalog.cards[b].name));
  return <Dialog title={starter.name} onClose={onClose} wide>
    <div className="em-stack">
      <p>{starter.plan}</p>
      <div className="em-row"><h3>Commander</h3><CardLink card={commander} /></div>
      <p>Swap in any of these {starter.reserves.length} reserve cards before your first duel.</p>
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
