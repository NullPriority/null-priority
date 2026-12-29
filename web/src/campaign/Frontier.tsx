import { Icon } from "./CampaignIcons";
import { CardArt, picture } from "./Collection";
import { rewardText } from "./Encounter";
import { Alternate, LandmarkDetail, locationOf, Mission } from "./Mission";
import "./mission.css";
import { WarTable } from "./WarTable";
import { Alliance } from "./Alliance";
import type { Choice, Controls, Section } from "./types";

export function FocusControl({ state, apply, busy }: Controls) {
  return <label className="em-focus">Next reward focus
    <select value={state.focus} disabled={busy} onChange={event => {
      const focus = event.target.value;
      if (focus === "balanced" || focus === "creatures" || focus === "spells" || focus === "artifacts") {
        void apply({ op: "focus", focus });
      }
    }}>
      <option value="balanced">Balanced</option>
      <option value="creatures">Creatures</option>
      <option value="spells">Spells</option>
      <option value="artifacts">Artifacts</option>
    </select>
  </label>;
}

type Props = Controls & { onEncounter: (value: Choice) => void; go: (section: Section) => void };

function ChapterTrack({ state, go, busy }: Props) {
  const occupied = Object.values(state.towns).filter(t => t.occupied).length;
  return <div className="em-row em-progress">
    <span className="em-kicker">{state.complete ? "Chapter complete" : state.phase === "boss"
      ? "Final siege" : "Expedition " + state.step + " of 6"}</span>
    <ol aria-label="Campaign journey">
      {["Crisis", "Opportunity", "Crisis", "Opportunity", "Crisis", "Opportunity", "Final siege"].map((step, index) =>
        <li key={index} aria-current={!state.complete && state.step === index + 1 ? "step" : undefined}
          title={step} aria-label={step + " " + (index + 1)} data-finished={state.step > index + 1 || state.complete}>
          <Icon name={index === 6 ? "scout" : index % 2 ? "compass" : "swords"} size={16} />
        </li>)}
    </ol>
    <button type="button" className="em-link" onClick={() => go("scout")} disabled={busy}>
      <Icon name="scout" size={17} />
      {state.complete ? "Region secured" : !occupied ? "No towns lost" : occupied + " occupied · " + (occupied * 3) + " boss cards"}
      <Icon name="arrow" size={16} />
    </button>
  </div>;
}

function Ending({ state, catalog, go }: Props) {
  const commander = catalog.cards[catalog.starters[state.starter].deck.commander];
  return <section className="em-orders-detail em-ending">
    <div className="em-foe-cover">
      <CardArt card={commander} eager />
      <div><span className="em-kicker">{state.assisted ? "Assisted victory" : "Victory"} · Chapter I</span>
        <h2>The frontier stands</h2></div>
    </div>
    <div className="em-action-copy">
      <p>The banners of {catalog.refuge} fly over all four towns. {commander.name} has broken the siege.</p>
      <div className="em-chapter-stats">
        <b>{state.history.filter(row => row.outcome === "win").length} victories</b>
        <b>{state.packs.length} packs earned</b>
      </div>
      <button className="em-primary" type="button" onClick={() => go("rewards")}>View chapter rewards</button>
      <p>Review your journey in Rewards or start again from the guide.</p>
    </div>
  </section>;
}

type FrontierProps = Props & { location?: string; setLocation: (id: string) => void };

export function Frontier(props: FrontierProps) {
  const { state, catalog, onEncounter, go, busy, location, setLocation } = props;
  const hero = catalog.cards[catalog.starters[state.starter].deck.commander];
  const bossCard = catalog.cards[catalog.enemies[state.boss.enemy].commander];
  const boss = state.phase === "boss";
  const crisis = state.phase === "crisis";
  const choices = boss ? [state.boss] : state.choices;
  const selected = choices.find(c => c.id === location) ?? (!location ? choices[0] : undefined);
  const place = selected ? locationOf(selected) : location ?? "refuge";
  const others = choices.filter(c => c.id !== selected?.id);
  const ignored = crisis && selected && others[0]?.town;
  const choose = (entry: Choice) => setLocation(entry.id);
  const select = (id: string) => {
    const offer = choices.find(c => locationOf(c) === id);
    setLocation(offer?.id ?? id);
  };
  const towns = Object.values(catalog.towns).map(site => ({
    id: site.id, role: site.id, name: site.name, occupied: state.towns[site.id].occupied,
    front: choices.some(c => c.kind !== "expedition" && c.town === site.id),
    threatened: choices.some(c => c.kind === "defense" && c.town === site.id),
    expedition: choices.some(c => c.kind === "expedition" && c.town === site.id),
    protected: Boolean(state.towns[site.id].protected_through),
    liberated: state.last_result?.kind === "liberation" && state.last_result.outcome === "win" && state.last_result.town === site.id,
    atRisk: site.id === ignored && !state.towns[site.id].occupied,
  }));
  const raid = choices.some(c => c.kind === "raid");
  const advice = crisis ? (choices.every(c => c.kind === "defense")
    ? "Defend one town. The other falls, even if you win." : "Choose one front. Occupied towns can be liberated.")
    : boss ? "Prepare at Emberwatch or select the stronghold. The frontier will wait."
    : "Liberate an occupied town or take a supply mission for a stronger pack.";
  return <div className="em-expedition">
    <ChapterTrack {...props} />
    {!state.complete && <header className="em-dilemma">
      <h2>{boss ? "Face the final siege" : crisis ? "Two fronts. One choice." : "Choose an expedition"}</h2>
      <p>{advice}</p>
    </header>}
    <section className="em-frontier" aria-label="Frontier decisions">
      <div className="em-chart">
        <WarTable towns={towns} selectedId={place} onSelect={select} onLandmark={select} raid={raid}
          commander={picture(hero)} boss={picture(bossCard)} completed={state.complete} finale={boss || state.complete} />
      </div>
      <div className="em-orders">
        <span className="stat-accessible" aria-live="polite" aria-atomic="true">
          {selected ? selected.title + " · " + rewardText(selected) : catalog.towns[place]?.name ?? place}
        </span>
        {state.pending && <button className="em-primary" type="button" onClick={() => go("rewards")}>
          Choose your earned cards to continue</button>}
        {state.complete && place === "refuge" ? <Ending {...props} /> : selected ?
          <Mission {...props} entry={selected} choose={choose} /> : <LandmarkDetail {...props} location={place} />}
        {state.complete && place !== "refuge" &&
          <button type="button" className="em-quiet" onClick={() => select("refuge")}>View chapter ending</button>}
        {!!others.length && <section className="em-alternates" aria-label="Other expeditions">
          <h3>{crisis ? selected ? "The other front" : "Choose a front" : boss ? "Ready for the siege" : "Other routes"}</h3>
          {others.map(entry => <Alternate {...props} key={entry.id} entry={entry} choose={choose} />)}
        </section>}
      </div>
      <section className="em-refuge">
        <div><span className="em-kicker"><Icon name="shield" size={15} /> Safe refuge</span><h3>{catalog.refuge}</h3></div>
        {!state.complete && <FocusControl {...props} />}
        <div className="em-inline">
          <button type="button" className="em-quiet" disabled={busy} onClick={() => go("deck")}>Edit deck</button>
          <button type="button" className="em-quiet" disabled={busy} onClick={() => onEncounter(state.practice)}>Free practice</button>
        </div>
      </section>
    </section>
    <Alliance {...props} />
  </div>;
}
