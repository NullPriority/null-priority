import { useState } from "react";
import { Icon } from "./CampaignIcons";
import { CardArt, CardLink, picture } from "./Collection";
import { Changes, names, rewardText } from "./Encounter";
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

function Expedition({ entry, selected, catalog, state, busy, onEncounter, go }: Props & {
  entry: Choice; selected: boolean;
}) {
  const enemy = catalog.enemies[entry.enemy];
  const commander = catalog.cards[enemy.commander];
  const town = entry.town ? catalog.towns[entry.town] : undefined;
  const liberation = entry.kind === "liberation";
  const title = entry.kind === "boss" ? "Review siege" : (liberation ? "Review liberation" : "Review duel");
  return <article className="em-option" data-selected={selected}>
    <div className="em-row">
      <span className="em-kicker">{names[entry.kind]}</span>
      {town && <small>{state.towns[town.id].occupied ? "Occupied" : "Friendly"}</small>}
    </div>
    <h3>{entry.title}</h3>
    <div className="em-enemy em-enemy-small">
      <CardArt card={commander} />
      <div><CardLink card={commander} /><p>{enemy.plan}</p></div>
    </div>
    {town && <p><strong>{liberation ? "Reopen" : entry.kind === "expedition" ? "Theme" : "Protect"}</strong> · {town.specialty}</p>}
    {entry.doctrines.length > 0 && <p className="em-warning">Reinforced by {entry.doctrines.map(id => catalog.towns[id].name).join(", ")}</p>}
    {town && (entry.kind === "defense" || liberation) && <details>
      <summary>{liberation ? "What liberation removes" : "If the town falls"} · 3 boss cards</summary>
      <Changes catalog={catalog} townId={town.id} reverse={liberation} />
    </details>}
    <div className="em-row em-option-action">
      <b>{rewardText(entry)}</b>
      <button type="button" className="em-primary" disabled={busy} aria-label={(state.pending ? "Claim reward before " : title + " · ") + entry.title}
        onClick={() => state.pending ? go("rewards") : onEncounter(entry)}>
        {state.pending ? "Choose reward" : title}<Icon name="arrow" size={16} />
      </button>
    </div>
  </article>;
}

export function Frontier(props: Props) {
  const { state, catalog, onEncounter, go, busy } = props;
  const [selectedId, setTown] = useState<string | undefined>(state.choices[0]?.town ?? undefined);
  const town = selectedId ? catalog.towns[selectedId] : undefined;
  const occupied = Object.values(state.towns).filter(t => t.occupied).length;
  const commander = catalog.cards[catalog.starters[state.starter].deck.commander];
  const bossCard = catalog.cards[catalog.enemies[state.boss.enemy].commander];
  const boss = state.phase === "boss";
  const crisis = state.phase === "crisis";
  const choices = boss ? [state.boss] : state.choices;
  const selected = town && choices.find(choice => choice.town === town.id);
  const towns = Object.values(catalog.towns).map(site => ({
    id: site.id, role: site.id, name: site.name, occupied: state.towns[site.id].occupied,
    front: choices.some(choice => choice.kind !== "expedition" && choice.town === site.id), protected: Boolean(state.towns[site.id].protected_through),
  }));
  return <>
    <div className="em-row em-progress">
      <span className="em-kicker">{state.complete ? "Chapter complete" : boss ? "Final siege" : "Expedition " + state.step + " of 6"}</span>
      <ol aria-label="Campaign journey">
        {["Crisis", "Opportunity", "Crisis", "Opportunity", "Crisis", "Opportunity", "Final siege"].map((step, index) =>
          <li key={index} aria-current={!state.complete && state.step === index + 1 ? "step" : undefined}
            title={step} aria-label={step + " " + (index + 1)} data-finished={state.step > index + 1 || state.complete}>
            <Icon name={index === 6 ? "scout" : index % 2 ? "compass" : "swords"} size={15} />
          </li>)}
      </ol>
      <button type="button" className="em-link" onClick={() => go("scout")} disabled={busy}>
        {state.complete ? "Siege won" : occupied + " occupied · " + (occupied * 3) + " boss replacements"}
        <Icon name="arrow" size={16} />
      </button>
    </div>
    <section className="em-frontier">
      <div className="em-chart">
        <WarTable towns={towns} selectedId={selectedId} onSelect={setTown}
          commander={picture(commander)} boss={picture(bossCard)} completed={state.complete} finale={boss || state.complete} />
        {town && <section className="em-local">
          <div className="em-row">
            <h3>{town.name}</h3>
            {selected && !state.pending && <button type="button" className="em-link" disabled={busy}
              onClick={() => onEncounter(selected)}>Inspect {names[selected.kind].toLowerCase()} <Icon name="arrow" size={16} /></button>}
          </div>
          <p>{state.towns[town.id].occupied ? "Closed · " : ""}{town.specialty}</p>
          {state.towns[town.id].protected_through && <p>Protected through crisis {state.towns[town.id].protected_through}.</p>}
          <details><summary>{town.doctrine} · {state.towns[town.id].occupied ? "Active boss changes" : "Occupation risk"}</summary>
            <Changes catalog={catalog} townId={town.id} /></details>
        </section>}
        <Alliance {...props} />
      </div>
      <div className="em-stack em-orders">
        {state.complete ? <div className="em-ending em-panel em-stack">
          <span className="em-kicker"><Icon name="scout" /> {state.assisted ? "Assisted victory" : "Victory"}</span>
          <h2>The frontier stands</h2>
          <p>The banners of {catalog.refuge} fly over all four towns. {commander.name} has broken the siege.</p>
          <p>{state.history.filter(row => row.outcome === "win").length} victories · {state.packs.length} packs earned</p>
          <button className="em-primary" type="button" onClick={() => go("rewards")}>View chapter rewards</button>
          <p>Review your journey in Rewards or start again from the guide.</p>
        </div> : <>
          <div>
            <h2>{boss ? "Face the final siege" : crisis ? "Two fronts. One choice." : "Choose an expedition"}</h2>
            <p>{boss ? "Prepare as long as you need. A free assisted attempt can remove all occupation upgrades."
              : crisis ? "Answer one call. Any friendly town you leave behind falls, even if you win."
              : "Recover a town or strengthen your collection. Each route takes one duel."}</p>
          </div>
          {state.pending && <button className="em-primary" type="button" onClick={() => go("rewards")}>
            Choose your earned cards to continue</button>}
          {choices.map(entry => <Expedition {...props} key={entry.id} entry={entry} selected={entry.town === selectedId} />)}
        </>}
      </div>
    </section>
    <section className="em-panel em-row em-refuge">
      <div><span className="em-kicker">Safe refuge</span><h3>{catalog.refuge}</h3>
        <p>Practice and preparation never spend an expedition.</p></div>
      {!state.complete && <FocusControl {...props} />}
      <div className="em-inline">
        <button type="button" className="em-quiet" disabled={busy} onClick={() => go("deck")}>Edit deck</button>
        <button type="button" className="em-quiet" disabled={busy} onClick={() => onEncounter(state.practice)}>Free practice</button>
      </div>
    </section>
  </>;
}
