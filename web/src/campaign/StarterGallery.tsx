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
  const first = [ids.includes("sram") ? "sram" : "isamaru", "goreclaw", "talrand", "ayara", "torbran", "tatyova"];
  return [...new Set([...first.filter(id => ids.includes(id)), ...ids])].map(id => catalog.starters[id]);
}

export function Identity({ card, short = false }: { card: Card; short?: boolean }) {
  const symbols = Object.keys(colors).filter(color => card.colors.includes(color));
  const label = colorNames(symbols);
  return <span className="em-identity" title={label}>
    <ManaText text={symbols.map(color => "{" + color + "}").join("") || "{C}"} />
    {!short && <span>{label}</span>}
  </span>;
}

export function Bracket({ starter, id }: { starter: Starter; id?: string }) {
  if (!starter.bracket) return null;
  return <span className="em-bracket" id={id} title={"Starter bracket " + starter.bracket}
    aria-label={"Bracket " + starter.bracket}>B{starter.bracket}</span>;
}

export function Signatures({ catalog, starter }: { catalog: Catalog; starter: Starter }) {
  const cards = (starter.signatures ?? []).map(id => catalog.cards[id]).filter(Boolean);
  if (!cards.length) return null;
  return <div className="em-signatures">
    <span>Signature cards</span>
    {cards.map(card => <CardLink card={card} key={card.id} />)}
  </div>;
}

export function AllyPreview({ catalog, starter }: { catalog: Catalog; starter: Starter }) {
  const [open, setOpen] = useState(false);
  const [inspect, setInspect] = useState<Starter | null>(null);
  const leader = catalog.cards[starter.deck.commander];
  if (leader.colors.length !== 1) return <p className="em-ally-hint">
    Start with both colors. This advanced route skips mentors and alliances.</p>;
  const peers = initialLeaders(catalog).filter(s => {
    const card = catalog.cards[s.deck.commander];
    return card.id !== leader.id && card.colors.length === 1 && card.colors[0] === leader.colors[0];
  });
  const offers = Object.values(catalog.allies ?? {});
  const direct = offers.filter(a => a.origins.includes(starter.id));
  const routes = (direct.length ? direct : offers.filter(a => peers.some(p => a.origins.includes(p.id)))).map(ally => {
    const card = catalog.cards[ally.deck.commander];
    const added = colorNames(card.colors.filter(color => !leader.colors.includes(color)));
    return { ally, card, added };
  });
  if (!routes.length && !peers.length) return null;
  const name = leader.name.split(",")[0];
  return <>
    <div className="em-ally-hint">
      {peers.length > 0 && <div>After one expedition, meet {peers.map((p, i) => <span key={p.id}>
        {i > 0 && (i === peers.length - 1 ? " or " : ", ")}
        <button className="em-link" type="button" onClick={() => setInspect(p)} aria-haspopup="dialog">
          {catalog.cards[p.deck.commander].name.split(",")[0]}
        </button>
      </span>)}.</div>}
      {routes.length > 0 && <div>Allies after expeditions 2 and 5.{" "}
        <button type="button" className="em-link" aria-haspopup="dialog" onClick={() => setOpen(true)}>
          Meet your allies <Icon name="arrow" size={14} />
        </button>
      </div>}
    </div>
    {open && <Dialog title={"Allies for " + name} onClose={() => setOpen(false)} wide>
      <p>At {catalog.refuge}, recruit your first ally after two expeditions and your second after five.
        Both are free. Each keeps a separate deck, and you can switch leaders between duels.</p>
      {peers.length > 0 && <div className="em-mentor-preview">
        <strong>After expedition 1 · Choose a mentor</strong>
        <p>Try a second {colorNames(leader.colors).toLowerCase()} deck without spending an alliance.</p>
        <div className="em-inline">{peers.map(p => <button key={p.id} type="button" className="em-link"
          onClick={() => setInspect(p)}>{catalog.cards[p.deck.commander].name} <Bracket starter={p} /></button>)}</div>
      </div>}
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
      <p className="em-hint">Lead with a one-color deck to preview a gradual rebuild when available.
        The full ally deck is always included.</p>
    </Dialog>}
    {inspect && <StarterCards catalog={catalog} starter={inspect} onClose={() => setInspect(null)} />}
  </>;
}

export function StarterCards({ catalog, starter, onClose }: { catalog: Catalog; starter: Starter; onClose: () => void }) {
  const commander = catalog.cards[starter.deck.commander];
  const deck = Object.entries(starter.deck.cards).sort(([a], [b]) => catalog.cards[a].name.localeCompare(catalog.cards[b].name));
  return <Dialog title={starter.name} onClose={onClose} wide>
    <div className="em-stack">
      <p>{starter.plan}</p>
      <div className="em-row"><h3>Commander <Bracket starter={starter} /></h3><CardLink card={commander} /></div>
      <Signatures catalog={catalog} starter={starter} />
      {starter.reserves.length > 0 && <>
        <p>Choose from {starter.reserves.length} reserve cards to customize this deck between duels.</p>
        <ul className="em-list-grid">{starter.reserves.map(id =>
          <li key={id}><CardLink card={catalog.cards[id]} /></li>)}</ul>
      </>}
      <details><summary>Review the 99 cards in your library</summary>
        <ul className="em-list-grid">{deck.map(([id, count]) =>
          <li key={id}>{count} × <CardLink card={catalog.cards[id]} /></li>)}</ul>
      </details>
    </div>
  </Dialog>;
}

type GalleryProps = { catalog: Catalog; chosen: Starter; onSelect: (id: string) => void; busy: boolean };

function Portrait({ catalog, starter, chosen, onSelect, busy, expanded = false }: GalleryProps & {
  starter: Starter; expanded?: boolean;
}) {
  const card = catalog.cards[starter.deck.commander];
  const selected = chosen.id === starter.id;
  const description = (expanded ? "roster-" : "starter-") + starter.id;
  const shortName = card.name.split(",")[0];
  return <button className="em-starter" type="button" aria-pressed={selected}
    aria-label={card.name} aria-describedby={starter.bracket || card.colors.length > 1 ? description + " " + description + "-badge" : description}
    disabled={busy} onClick={() => onSelect(starter.id)}>
    <CardArt card={card} eager={!expanded} />
    {card.colors.length > 1 ? <span className="em-advanced" id={description + "-badge"}>Advanced</span>
      : <Bracket starter={starter} id={description + "-badge"} />}
    {selected && <span className="em-starter-seal"><Icon name="shield" size={20} /></span>}
    <span className="em-starter-info" id={description}>
      <strong>{shortName}</strong>
      <span>{starter.archetype ?? starter.name}</span>
      <Identity card={card} short />
    </span>
  </button>;
}

export function StarterGallery({ catalog, chosen, onSelect, busy }: GalleryProps) {
  const [dialog, show] = useState<"roster" | "compare" | null>(null);
  const [color, setColor] = useState("");
  const starters = initialLeaders(catalog);
  const subset = starters.filter(s => !color || catalog.cards[s.deck.commander].colors.includes(color));
  const featured = starters.slice(0, 6);
  // A newly chosen specialist occupies the recommendation slot of the same color.
  if (!featured.includes(chosen)) {
    const selected = catalog.cards[chosen.deck.commander];
    const index = featured.findIndex(s => catalog.cards[s.deck.commander].colors.join() === selected.colors.join());
    featured[index >= 0 ? index : 0] = chosen;
  }
  function choose(id: string) {
    onSelect(id);
    show(null);
    setColor("");
  }
  function close() {
    show(null);
    setColor("");
  }
  return <section className="em-selection">
    <div className="em-row em-chooser-title">
      <h2 id="commander-prompt">Choose your commander</h2>
      <div className="em-gallery-actions">
        {starters.length > 6 && <button className="em-link" type="button" aria-haspopup="dialog"
          onClick={() => show("roster")}><Icon name="deck" size={16} /> Show all {starters.length}</button>}
        <button className="em-link" type="button" aria-haspopup="dialog" onClick={() => show("compare")}>
          <Icon name="swap" size={17} /> Compare decks
        </button>
      </div>
    </div>
    <div className="em-commanders" role="group" aria-labelledby="commander-prompt">
      {featured.map(starter => <Portrait key={starter.id} {...{ starter, catalog, chosen, busy, onSelect }} />)}
    </div>
    {dialog && <Dialog title={dialog === "roster" ? "All starting commanders" : "Compare starter decks"} wide onClose={close}>
      <div className="em-roster-tools">
        <label>Color
          <select value={color} aria-label="Filter commanders by color" onChange={event => setColor(event.target.value)}>
            <option value="">All colors</option>
            {Object.entries(colors).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          </select>
        </label>
        <span aria-live="polite">{subset.length} of {starters.length} commanders</span>
        <button type="button" className="em-link" onClick={() => show(dialog === "roster" ? "compare" : "roster")}>
          <Icon name="swap" size={16} />{dialog === "roster" ? "Compare decks" : "View gallery"}
        </button>
      </div>
      {dialog === "roster" ? <div className="em-commanders em-roster" role="group" aria-label="All commanders">
        {subset.map(starter => <Portrait key={starter.id} {...{ starter, catalog, chosen, busy }}
          expanded onSelect={choose} />)}
      </div> : <>
        <p className="em-compare-intro">B1 and B2 are the starting deck brackets. Role counts cover the 99 library cards.</p>
        <div className="em-deck-comparison em-compare-starters">
          {subset.map(starter => {
            const card = catalog.cards[starter.deck.commander];
            const tally = counts(catalog, starter.deck);
            return <article key={starter.id}>
              <div className="em-row"><CardLink card={card} /><Identity card={card} short /></div>
              <div className="em-inline"><Bracket starter={starter} /><strong>{starter.archetype ?? starter.name}</strong></div>
              <p>{starter.plan}</p>
              <Signatures catalog={catalog} starter={starter} />
              <dl>
                <div><dt>Lands</dt><dd>{tally.land ?? 0}</dd></div>
                <div><dt>Ramp</dt><dd>{tally.ramp ?? 0}</dd></div>
                <div><dt>Draw</dt><dd>{tally.draw ?? 0}</dd></div>
                <div><dt>Interaction</dt><dd>{tally.interaction ?? 0}</dd></div>
              </dl>
              <button type="button" className="em-quiet" disabled={busy} aria-pressed={chosen.id === starter.id}
                onClick={() => choose(starter.id)}>Choose {card.name.split(",")[0]}</button>
            </article>;
          })}
        </div>
      </>}
    </Dialog>}
  </section>;
}
