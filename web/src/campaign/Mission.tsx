import { Icon } from "./CampaignIcons";
import { CardArt, CardLink } from "./Collection";
import { Changes, names, rewardText } from "./Encounter";
import type { Choice, Controls, Section, Town } from "./types";

export type Orders = Controls & {
  onEncounter: (value: Choice) => void;
  go: (section: Section) => void;
};

type Plan = Orders & { entry: Choice; choose: (entry: Choice) => void };

export function locationOf(entry: Choice) {
  return entry.town ?? entry.kind;
}

function reviewName(entry: Choice) {
  if (entry.kind === "boss") return "Review siege";
  if (entry.kind === "liberation") return "Review liberation";
  return "Review duel";
}

const threat: Record<Town["id"], string> = {
  crossroads: "faster mana", archive: "extra card draw", foundry: "stronger removal", sanctuary: "graveyard recovery",
};

function Consequences({ entry, state, catalog }: Plan) {
  const town = entry.town && catalog.towns[entry.town];
  const other = state.phase === "crisis" && state.choices.find(row => row.id !== entry.id)?.town;
  const ignored = other && catalog.towns[other];
  const boss = catalog.enemies[state.boss.enemy];
  const name = catalog.cards[boss.commander].name.split(",")[0];
  const rescue = entry.kind === "liberation";
  if (entry.kind === "boss") return <div className="em-plan-lines">
    <p><Icon name="scout" size={17} />{entry.doctrines.length
      ? entry.doctrines.length * 3 + " cards reinforce the boss." : "No towns reinforce the boss."}</p>
    <p>Retry freely. Assistance can remove all upgrades for one attempt.</p>
  </div>;
  if (entry.kind === "expedition" || entry.kind === "raid") return <div className="em-plan-lines">
    <p><Icon name="rewards" size={17} />{town ? town.specialty : "Extra cards for your chosen focus"}</p>
    <p>Town control stays the same. You spend one expedition.</p>
  </div>;
  const show = ignored || (rescue ? town : null);
  const lost = ignored && !state.towns[ignored.id].occupied;
  return <div className="em-plan-lines">
    {town && <p className="em-save-line"><Icon name="shield" size={17} />
      <span><b>{rescue ? "Restore" : "Keep"}</b> {town.specialty.toLowerCase()}</span>
    </p>}
    {ignored && <p className="em-cost-line"><Icon name="swords" size={17} />
      <span><b>{ignored.name} {lost ? "falls" : "stays occupied"}.</b>{" "}
      {name} {lost ? "gains" : "keeps"} {threat[ignored.id]}.</span></p>}
    {rescue && town && <p className="em-save-line"><Icon name="swap" size={17} />
      <span>Victory removes {name}’s {threat[town.id]}.</span></p>}
    {show && <details>
      <summary>{lost ? "Three cards the boss gains" : ignored ? "Three cards the boss keeps" : "Three cards you can remove"}</summary>
      <Changes catalog={catalog} townId={show.id} reverse={!ignored} />
    </details>}
  </div>;
}

export function Mission(props: Plan) {
  const { entry, catalog, state, busy, onEncounter, go } = props;
  const enemy = catalog.enemies[entry.enemy];
  const card = catalog.cards[enemy.commander];
  const title = reviewName(entry);
  return <section className="em-orders-detail" data-location-panel={locationOf(entry)}
    aria-labelledby="selected-place" key={entry.id}>
    <div className="em-foe-cover">
      <CardArt card={card} eager />
      <div>
        <span className="em-kicker">{names[entry.kind]} · {enemy.name}</span>
        <h3 id="selected-place">{entry.title}</h3>
      </div>
    </div>
    <div className="em-action-copy">
      <div className="em-foe-intro">
        <CardLink card={card} />
        <p>{enemy.plan}</p>
        {!!entry.doctrines.length && <small>Reinforced by {entry.doctrines.map(id => catalog.towns[id].name).join(", ")}</small>}
      </div>
      <Consequences {...props} />
      <div className="em-winnings">
        <div><small>Victory</small><b>{rewardText(entry)}</b></div>
        <button type="button" className="em-primary" disabled={busy}
          aria-label={(state.pending ? "Claim reward before " : title + " · ") + entry.title}
          onClick={() => state.pending ? go("rewards") : onEncounter(entry)}>
          {state.pending ? "Choose reward" : title}<Icon name="arrow" size={17} />
        </button>
      </div>
    </div>
  </section>;
}

export function Alternate({ entry, catalog, state, choose, onEncounter, busy, go }: Plan) {
  const commander = catalog.cards[catalog.enemies[entry.enemy].commander];
  const town = entry.town && catalog.towns[entry.town];
  const title = reviewName(entry);
  return <div className="em-branch">
    <button type="button" className="em-select-branch" disabled={busy} onClick={() => choose(entry)}
      aria-label={"Select " + entry.title}>
      <CardArt card={commander} />
      <span><strong>{entry.title}</strong>
        <small>{commander.name.split(",")[0]} · {town ? town.specialty : rewardText(entry)}</small></span>
    </button>
    <button type="button" className="em-quiet" disabled={busy} title={title}
      aria-label={(state.pending ? "Claim reward before " : title + " · ") + entry.title}
      onClick={() => { choose(entry); if (state.pending) go("rewards"); else onEncounter(entry); }}>
      <span>Review</span><Icon name="arrow" size={16} />
    </button>
  </div>;
}

export function LandmarkDetail({ location, catalog, state, go, onEncounter, busy }: Orders & { location: string }) {
  const town = catalog.towns[location];
  const stronghold = location === "boss";
  const commander = catalog.cards[stronghold ? catalog.enemies[state.boss.enemy].commander : catalog.starters[state.starter].deck.commander];
  if (town) {
    const status = state.towns[location];
    return <section className="em-landmark-detail em-stack">
      <span className="em-kicker">{status.occupied ? "Occupied" : status.protected_through ? "Protected" : "Friendly"}</span>
      <h3>{town.name}</h3>
      <p>{town.specialty}{status.occupied ? " · Specialty closed" : " · Available in the shop"}</p>
      {status.protected_through && <p>Protected through crisis {status.protected_through}.</p>}
      {!state.complete && <Changes catalog={catalog} townId={location} />}
      <button type="button" className="em-quiet" onClick={() => go(status.occupied ? "scout" : "market")}>
        {status.occupied ? "Inspect reinforcements" : "Visit shop"} <Icon name="arrow" size={15} /></button>
    </section>;
  }
  return <section className="em-orders-detail" data-location-panel={location}>
    <div className="em-foe-cover"><CardArt card={commander} eager />
      <div><span className="em-kicker">{stronghold ? "Stronghold" : "Safe refuge"}</span>
        <h3>{stronghold ? "The final siege" : catalog.refuge}</h3></div>
    </div>
    <div className="em-action-copy">
      <CardLink card={commander} />
      <p>{stronghold ? catalog.enemies[state.boss.enemy].plan : "Edit your deck, buy supplies or play a free practice duel. Your next expedition will wait."}</p>
      {stronghold ? <button className="em-primary" type="button" onClick={() => go("scout")}>Scout the boss</button>
        : <div className="em-inline">
          <button type="button" className="em-primary" onClick={() => go("deck")}>Prepare deck</button>
          <button type="button" className="em-quiet" disabled={busy} onClick={() => onEncounter(state.practice)}>Practise here</button>
        </div>}
    </div>
  </section>;
}
