import { useState } from "react";
import { CardArt, Inspect, roles } from "./Collection";
import { Icon } from "./CampaignIcons";
import type { Controls } from "./types";

export function Market({ state, catalog, busy, apply, onEdit }: Controls & { onEdit: (cards: string[]) => void }) {
  const [shop, setShop] = useState("all");
  const [query, setQuery] = useState("");
  const [affordable, setAffordable] = useState(false);
  const [selected, setSelected] = useState("");
  const [bought, setBought] = useState<string[]>([]);
  const item = state.shop.find(row => row.id === selected);
  const towns = Object.values(catalog.towns);
  const stock = state.shop.filter(row => {
    const card = catalog.cards[row.card];
    return (shop === "all" || (row.town ?? "refuge") === shop) && (!affordable || state.gold >= row.price)
      && [card.name, roles[card.role], card.type_line].some(t => t.toLowerCase().includes(query.trim().toLowerCase()));
  });
  async function purchase() {
    if (!item) return;
    const result = await apply({ op: "buy", id: item.id });
    setSelected("");
    if (result) setBought([item.card, ...bought]);
  }
  return <section className="em-stack">
    <div className="em-row">
      <div><span className="em-kicker">{catalog.refuge} · Market</span><h2>Provision your deck</h2></div>
      <button type="button" className="em-quiet" onClick={() => onEdit(bought)}>Edit deck <Icon name="arrow" size={16} /></button>
    </div>
    {bought.length > 0 && <div className="em-result em-row" data-win="true" role="status">
      <strong>{catalog.cards[bought[0]].name} added to your reserves.</strong>
      <button type="button" className="em-link" onClick={() => onEdit(bought)}>Compare in deck editor</button>
    </div>}
    <div className="em-market">
      <div className="em-panel em-stack">
        <label>Shop<select value={shop} onChange={event => setShop(event.target.value)}>
          <option value="all">All open shops</option>
          <option value="refuge">{catalog.refuge} · Essentials</option>
          {towns.map(town => <option value={town.id} key={town.id} disabled={state.towns[town.id].occupied}>
            {town.name}{state.towns[town.id].occupied && " · Occupied"}</option>)}
        </select></label>
        <label>Find a card or role<input type="search" value={query} onChange={event => setQuery(event.target.value)} /></label>
        <label className="em-check"><input type="checkbox" checked={affordable} onChange={event => setAffordable(event.target.checked)} />
          Within budget</label>
        <p>Essentials stay open. Reclaim occupied towns to restore specialty offers. Your collection stays yours.</p>
        {towns.map(town => <div key={town.id}><b>{town.name}</b>
          <p className={state.towns[town.id].occupied ? "em-warning" : undefined}>
            {state.towns[town.id].occupied && "Closed · "}{town.specialty}
          </p></div>)}
      </div>
      <div className="em-stack">
        <span className="em-hint">{stock.length} offers · Select a card to inspect before buying.</span>
        <div className="em-offer em-stock">{stock.map(row => {
          const card = catalog.cards[row.card];
          return <article key={row.id}><button type="button" aria-haspopup="dialog" onClick={() => setSelected(row.id)}>
            <CardArt card={card} />
            <div className="em-row"><small>{roles[card.role]}</small>
              <span className="em-gold" data-affordable={state.gold >= row.price}><Icon name="coin" size={15} />{row.price} gold</span></div>
            <strong>{card.name}</strong>
            <small>{row.town ? catalog.towns[row.town].name : "Essentials"} · {row.tier}</small>
          </button></article>;
        })}</div>
        {!stock.length && <p>No offers match these filters. You can always add free basics from the deck editor.</p>}
      </div>
    </div>
    {item && <Inspect card={catalog.cards[item.card]} busy={busy} onClose={() => setSelected("")}>
      <p>{state.gold >= item.price ? "Balance after purchase · " + (state.gold - item.price) + " gold"
        : "You need " + (item.price - state.gold) + " more gold."}</p>
      <button type="button" disabled={busy || state.gold < item.price} className="em-primary"
        onClick={() => void purchase()}>Buy for {item.price} gold</button>
    </Inspect>}
  </section>;
}
