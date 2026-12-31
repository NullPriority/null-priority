import { useState } from "react";
import { Icon } from "./CampaignIcons";
import { CardArt, CardLink, Dialog } from "./Collection";
import { Rules } from "./FieldGuide";
import { counts } from "./deck";
import type { Catalog, Choice, Controls, Enemy, Section } from "./types";

export const names = {
  defense: "Defense", liberation: "Liberation", raid: "Supply raid",
  expedition: "Expedition", practice: "Practice", boss: "Final siege",
};

export function rewardText(choice: Choice) {
  if (choice.kind === "practice") return "No cost or rewards";
  const { gold, packs, choose } = choice.reward;
  return [
    packs > 0 && (packs > 1 ? packs + " packs" :
      (choice.kind === "raid" || choice.kind === "expedition") ? "1 focused pack" : "1 pack"),
    choose > 0 && (choice.kind === "boss" ? "1 signature choice" : "Choose " + choose + " utility cards"),
    gold > 0 && gold + " gold",
  ].filter(Boolean).join(" + ");
}

export function Changes({ catalog, townId, enemy = catalog.enemies.boss, reverse = false }: {
  catalog: Catalog; townId: string; enemy?: Enemy; reverse?: boolean;
}) {
  const town = catalog.towns[townId];
  const changes = enemy.packages[townId];
  if (!changes) return null;
  const removed = reverse ? changes.in : changes.out;
  const added = reverse ? changes.out : changes.in;
  return <div className="em-doctrine">
    <b>{town.name} · {town.doctrine}</b>
    <p>{town.description}</p>
    <div className="em-exchanges">
      <small>Leaves deck</small><span /><small>Enters deck</small>
      {removed.map((card, i) => <div key={card}>
        <CardLink card={catalog.cards[card]} /><Icon name="arrow" size={14} />
        <CardLink card={catalog.cards[added[i]]} />
      </div>)}
    </div>
  </div>;
}

function Dossier({ catalog, choice, assisted = false, scouting }: {
  catalog: Catalog; choice: Choice; assisted?: boolean; scouting?: boolean;
}) {
  const enemy = catalog.enemies[choice.enemy];
  const commander = catalog.cards[enemy.commander];
  return <div className="em-stack">
    <div className="em-enemy">
      <CardArt card={commander} />
      <div>
        <span className="em-kicker">{enemy.name}</span>
        <h3><CardLink card={commander} /></h3>
        <p>{enemy.plan}</p>
      </div>
    </div>
    {!scouting && enemy.signature.length > 0 && <div className="em-inline"><b>Watch for</b>
      {enemy.signature.map(id => <CardLink key={id} card={catalog.cards[id]} />)}</div>}
    {enemy.counters.length > 0 && <div>
      <h3>Ways to prepare</h3>
      <ul>{enemy.counters.map(tip => <li key={tip}>{tip}</li>)}</ul>
    </div>}
    {assisted ? <p>Assistance removes all occupation upgrades for this attempt. The towns stay occupied until you win.</p>
      : !choice.doctrines.length ? <p>The enemy brings its base deck without occupation upgrades.</p>
      : <div className="em-stack"><h3>Enemy reinforcements</h3>
        {choice.doctrines.map(townId => <Changes key={townId} townId={townId} catalog={catalog} enemy={enemy} />)}</div>}
  </div>;
}

type Entry = Controls & { onEncounter: (value: Choice) => void; go: (section: Section) => void };

export function Scout({ state, catalog, onEncounter, go, busy }: Entry) {
  const ready = state.phase === "boss" && !state.pending;
  const signature = catalog.enemies[state.boss.enemy].signature;
  const composition = counts(catalog, state.loadouts[state.selected].deck);
  return <section className="em-scout">
    <div className="em-panel em-stack">
      <span className="em-kicker"><Icon name="scout" /> The final siege</span>
      <h2>{state.boss.title}</h2>
      <Dossier choice={state.boss} catalog={catalog} scouting />
    </div>
    <aside className="em-panel em-stack">
      <h3>{state.complete ? "Region secured" : ready ? "The siege awaits" : "Scout ahead"}</h3>
      <p>{state.complete ? "Your victory stands. Review your journey in Rewards."
        : ready ? "There is no time limit. You can practise, shop and change your deck between attempts."
        : state.pending ? "Claim your reward to continue."
        : "Each occupied town replaces three cards in this deck. Liberate a town to reverse the change."}</p>
      {ready && <button type="button" disabled={busy} className="em-primary"
        onClick={() => onEncounter(state.boss)}>Review final siege</button>}
      {!!signature.length && <>
        <h3>Signature cards</h3>
        <div className="em-signatures">{signature.map(id =>
          <CardLink key={id} card={catalog.cards[id]}>
            <CardArt card={catalog.cards[id]} /><span>{catalog.cards[id].name}</span>
          </CardLink>)}</div>
      </>}
      <div><strong>{state.selected} loadout</strong>
        <p>{composition.interaction ?? 0} interaction · {composition.reset ?? 0} board wipes · {composition.protection ?? 0} protection</p>
      </div>
      <button type="button" className="em-quiet" disabled={busy} onClick={() => go("deck")}>Prepare your deck</button>
      {state.pending && <button type="button" className="em-quiet" onClick={() => go("rewards")}>Choose reward</button>}
      <button type="button" className="em-quiet" disabled={busy} onClick={() => go("map")}>Back to frontier</button>
    </aside>
  </section>;
}

export function Encounter({ catalog, state, choice, busy, apply, onClose }: Controls & {
  choice: Choice; onClose: () => void;
}) {
  const [assisted, setAssisted] = useState(false);
  const practice = choice.kind === "practice";
  const boss = choice.kind === "boss";
  const town = choice.town ? catalog.towns[choice.town] : undefined;
  const other = !practice && state.phase === "crisis" ? state.choices.find(c => c.id !== choice.id)?.town : null;
  async function start() {
    const next = await apply({ op: "commit", choice_id: choice.id, ...(assisted ? { assisted: true } : {}) });
    if (!next?.game_id) onClose();
  }
  return <Dialog title={choice.title} onClose={onClose} busy={busy} wide>
    <div className="em-stack em-mission">
      <div className="em-row"><span className="em-kicker">{names[choice.kind]} · One duel</span>
        <b>{state.selected} loadout · {state.focus} focus</b></div>
      <Rules catalog={catalog} />
      <div className="em-briefing">
        <div className="em-stack">
          <Dossier catalog={catalog} choice={choice} assisted={assisted} />
        </div>
        <div className="em-stack">
          <h3>What is at stake</h3>
          {practice ? <p>Try your current deck for free. This duel won’t change the frontier, spend an expedition or grant rewards.</p> : <>
            <b>Win · {rewardText(choice)}</b>
            {town && choice.kind === "defense" && <p>Win to keep {town.name} and its specialty, {town.specialty}.
              Without a victory the town falls.</p>}
            {town && choice.kind === "liberation" && <p>Win to restore {town.name} and its specialty, {town.specialty}.
              Otherwise it remains occupied.</p>}
            {(choice.kind === "expedition" || choice.kind === "raid") && <p>Gain cards while leaving all town occupations in place.</p>}
            {other && <p className="em-warning">{catalog.towns[other].name} {state.towns[other].occupied
              ? "will stay occupied." : "will fall, even if you win."}</p>}
            {other && !state.towns[other].occupied && <Changes catalog={catalog} townId={other} />}
            {town && (choice.kind === "defense" || choice.kind === "liberation") &&
              <details><summary>{choice.kind === "liberation" ? "Boss changes reversed on victory" : "Boss upgrades without a victory"}</summary>
                <Changes catalog={catalog} townId={town.id} reverse={choice.kind === "liberation"} />
              </details>}
            {boss ? <>
              <p>A loss, draw or surrender gives no reward. You can prepare and retry without advancing time.</p>
              <label className="em-check"><input type="checkbox" checked={assisted} disabled={busy}
                onChange={event => setAssisted(event.target.checked)} />
                <span>Assisted siege · Remove all occupation upgrades for this attempt. Rewards stay the same.</span></label>
            </> : <p>A loss, draw or surrender spends this expedition and grants {choice.reward.defeat_gold} gold instead of a victory reward.</p>}
          </>}
        </div>
      </div>
    </div>
    <div className="em-row em-confirm"><p>Starting locks both decks for this duel.</p>
      <div className="em-actions">
        <button type="button" className="em-quiet" disabled={busy} onClick={onClose}>Go back</button>
        <button type="button" className="em-primary" disabled={busy} onClick={() => void start()}>
          {busy ? "Preparing…" : practice ? "Start practice" : assisted ? "Start assisted siege" : "Start duel"}
          <Icon name="swords" />
        </button>
      </div>
    </div>
  </Dialog>;
}
