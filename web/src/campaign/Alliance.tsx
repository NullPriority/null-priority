import { useState } from "react";
import { Icon } from "./CampaignIcons";
import { AllianceLoadouts, ChooseBuild } from "./AllianceLoadouts";
import { CardArt, CardLink, Dialog } from "./Collection";
import { Identity, StarterCards, colorNames } from "./StarterGallery";
import { changes, counts } from "./deck";
import type { Catalog, Controls, Deck, Progress, Section, Starter } from "./types";
import "./alliance.css";

type Props = Controls & { go: (next: Section) => void };

function additions(state: Progress, catalog: Catalog, ally: Starter) {
  const kit = { ...ally.deck.cards, [ally.deck.commander]: 1 };
  for (const reserve of ally.reserves) kit[reserve] = (kit[reserve] ?? 0) + 1;
  return Object.keys(kit).reduce((total, id) =>
    total + (catalog.cards[id].basic ? 0 : Math.max(0, kit[id] - (state.collection[id] ?? 0))), 0);
}

function LibraryChange({ catalog, current, next }: { catalog: Catalog; current: Deck; next: Deck }) {
  const delta = changes(current, next);
  const before = counts(catalog, current);
  const after = counts(catalog, next);
  const total = delta.reduce((n, row) => n + Math.max(row.delta, 0), 0);
  return <section className="em-library-change">
    <div className="em-row">
      <h3>How the deck changes</h3>
      <span>{total} of 99 library cards change</span>
    </div>
    <dl className="em-ally-roles">
      {(["land", "ramp", "draw", "interaction"] as const).map((key, i) =>
        <div key={key}><dt>{["Lands", "Ramp", "Draw", "Interaction"][i]}</dt>
          <dd>{before[key] ?? 0} → {after[key] ?? 0}</dd></div>)}
    </dl>
    {[true, false].map(mana => {
      const rows = delta.filter(row => (catalog.cards[row.id].role === "land") === mana);
      return <details key={String(mana)} open={mana}>
        <summary>{mana ? "Mana base" : "Other library cards"} · {rows.reduce((n, row) => n + Math.max(row.delta, 0), 0)} in</summary>
        <div className="em-delta">
          {[false, true].map(add => {
            const cards = rows.filter(row => (row.delta > 0) === add);
            return <div key={String(add)}>
              <strong>{add ? "Coming in" : "Coming out"}</strong>
              {!cards.length && <p>None</p>}
              {cards.map(({ id, delta }) => <div key={id}>
                <span>{Math.abs(delta)} ×</span><CardLink card={catalog.cards[id]} />
              </div>)}
            </div>;
          })}
        </div>
      </details>;
    })}
  </section>;
}

function Recruit({ catalog, state, apply, busy, close }: Controls & { close: () => void }) {
  const [choice, choose] = useState("");
  const [gradual, setGradual] = useState(true);
  const [confirm, ask] = useState("");
  const [inspect, setInspect] = useState(false);
  const options = state.alliance_choices.map(id => catalog.allies[id]);
  const ally = options.find(candidate => candidate.id === choice) ?? options[0];
  const origin = catalog.starters[state.origin];
  const commander = catalog.cards[origin.deck.commander];
  const leader = catalog.cards[ally.deck.commander];
  const colors = colorNames(leader.colors.filter(color => !commander.colors.includes(color)));
  const final = confirm === ally.id;
  const plan = state.bridges?.[ally.id];
  const loadout = plan?.available && gradual ? "Siege" : "Field";
  const current = state.loadouts[state.selected].deck;
  if (final) return <Dialog key="confirm" title={"Recruit " + leader.name + "?"} busy={busy} onClose={() => ask("")}>
    <div className="em-stack">
      <p>This is your one alliance for the chapter. You can switch freely between {commander.name} and
        {" "}{leader.name} between duels, with separate saved loadouts.</p>
      <p>{ally.name} will become active. You gain {additions(state, catalog, ally)} missing nonbasic cards.
        Shared copies stay in your collection without earning duplicate gold. The expedition clock stays put.</p>
      {plan?.available && <p>{loadout === "Siege"
        ? <>Start with <strong>Siege</strong> and keep {99 - plan.spells - plan.lands} of your 99 library cards. Field holds the full ally deck.</>
        : <>Start with <strong>Field</strong>, the full ally deck. Siege keeps {99 - plan.spells - plan.lands} of your current library cards.</>}
        {" "}Switch for free between duels.</p>}
      <div className="em-actions">
        <button type="button" className="em-quiet" disabled={busy} onClick={() => ask("")}>Go back</button>
        <button type="button" className="em-primary" disabled={busy} onClick={async () => {
          await apply({ op: "recruit", starter: ally.id, loadout });
          close();
        }}>Recruit &amp; lead</button>
      </div>
    </div>
  </Dialog>;
  return <Dialog title="Choose an ally" onClose={close} wide>
    <div className="em-stack em-mission">
      <p>Recruit one ally for free, or keep your current plan. Your original deck and its loadouts stay saved.</p>
      <div className="em-allies" role="group" aria-label="Available allies">
        {options.map(option => {
          const card = catalog.cards[option.deck.commander];
          return <button className="em-ally-choice" key={option.id} type="button" aria-pressed={option.id === ally.id}
            aria-label={card.name} onClick={() => { if (option.id !== ally.id) setGradual(true); choose(option.id); }}>
            <CardArt card={card} />
            <span><strong>{card.name}</strong><Identity card={card} />
              <small>{option.archetype ?? option.name}</small></span>
          </button>;
        })}
      </div>
      <div className="em-alliance-plans">
        <div>
          <span className="em-kicker">{state.selected} · Original plan</span>
          <CardLink card={commander} /><p>{origin.plan}</p>
        </div>
        <div>
          <span className="em-kicker">New commander · Adds {colors}</span>
          <CardLink card={leader} /><p>{ally.plan}</p>
          <button className="em-link" type="button" onClick={() => setInspect(true)}>Review deck &amp; reserves</button>
        </div>
      </div>
      <AllianceLoadouts catalog={catalog} plan={plan} gradual={gradual} setGradual={setGradual}>
        <LibraryChange catalog={catalog} current={current} next={ally.deck} />
      </AllianceLoadouts>
    </div>
    <div className="em-row em-confirm">
      <span className="em-hint">One ally per chapter · No gold or expedition cost</span>
      <div className="em-actions">
        <button type="button" className="em-quiet" onClick={close}>Not now</button>
        <button type="button" className="em-primary" onClick={() => ask(ally.id)}>Recruit {leader.name.split(",")[0]} · {loadout}</button>
      </div>
    </div>
    {inspect && <StarterCards catalog={catalog} starter={ally} onClose={() => setInspect(false)} />}
  </Dialog>;
}

export function Alliance(props: Props) {
  const { catalog, state, busy, apply, go } = props;
  const [open, setOpen] = useState(false);
  const recruited = state.recruits?.[0];
  const available = Boolean(state.alliance_choices?.length) && !state.complete && !recruited;
  if (state.active || (!available && !recruited)) return null;
  const leaders = recruited ? [state.origin, recruited] : state.alliance_choices;
  const active = catalog.starters[state.starter];
  return <section className="em-alliance" aria-label="Alliance at the refuge">
    <div className="em-row">
      <span className="em-kicker"><Icon name="shield" size={16} /> {catalog.refuge} · Alliance</span>
      {available && <span className="em-hint">Optional · Free</span>}
    </div>
    {available ? <div className="em-row">
      <div className="em-ally-offer">
        <span>{leaders.map(id => <CardArt key={id} card={catalog.cards[catalog.allies[id].deck.commander]} />)}</span>
        <div><h3>Bring in a second color</h3><p>Keep your deck and recruit one new commander.</p></div>
      </div>
      <button className="em-primary" type="button" disabled={busy || !!state.pending} onClick={() => setOpen(true)}>
        Review allies <Icon name="arrow" size={16} /></button>
    </div> : <>
      <p>Choose who leads the next duel. Each commander keeps their own loadouts. Future packs follow the active leader.</p>
      <div className="em-allies" role="group" aria-label="Campaign commanders">
        {leaders.map(id => {
          const leader = catalog.starters[id];
          const card = catalog.cards[leader.deck.commander];
          return <button key={id} className="em-ally-choice" type="button" aria-pressed={id === state.starter}
            aria-label={"Lead with " + card.name} disabled={busy || !!state.pending || id === state.starter}
            onClick={() => void apply({ op: "lead", starter: id })}>
            <CardArt card={card} /><span><strong>{card.name.split(",")[0]}</strong><Identity card={card} short />
              <small>{id === state.starter ? "Leading" : "Switch for free"}</small></span>
          </button>;
        })}
      </div>
      <ChooseBuild {...props} />
      <div className="em-row"><b>{active.name} · {state.selected}</b>
        <button className="em-link" type="button" disabled={busy}
          onClick={() => go(state.pending ? "rewards" : "deck")}>{state.pending ? "Claim cards before switching" : "Manage loadouts"}</button>
      </div>
    </>}
    {available && open && !state.pending && <Recruit {...props} close={() => setOpen(false)} />}
  </section>;
}
