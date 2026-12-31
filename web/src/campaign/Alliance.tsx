import { useState } from "react";
import { Icon } from "./CampaignIcons";
import { AllianceLoadouts, ChooseBuild } from "./AllianceLoadouts";
import { CardArt, CardLink, Dialog } from "./Collection";
import { Bracket, Identity, Signatures, StarterCards, colorNames } from "./StarterGallery";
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

type Invitation = "mentor" | "recruit";

function Recruit({ catalog, state, apply, busy, close, kind, options }: Controls & {
  close: () => void; kind: Invitation; options: Starter[];
}) {
  const [choice, choose] = useState("");
  const [gradual, setGradual] = useState(true);
  const [confirm, ask] = useState("");
  const [inspect, setInspect] = useState(false);
  const mentor = kind === "mentor";
  const ally = options.find(candidate => candidate.id === choice) ?? options[0];
  const current = state.loadouts[state.selected].deck;
  const active = catalog.starters[state.starter];
  const commander = catalog.cards[current.commander];
  const leader = catalog.cards[ally.deck.commander];
  const baseColors = catalog.cards[catalog.starters[state.origin ?? state.starter].deck.commander].colors;
  const added = colorNames(leader.colors.filter(color => !baseColors.includes(color)));
  const mono = commander.colors.length === 1;
  const plan = !mentor && mono ? state.bridges?.[ally.id] : undefined;
  const loadout = plan?.available && gradual ? "Siege" : "Field";
  const nextName = leader.name.split(",")[0];
  const missing = additions(state, catalog, ally);
  const position = state.recruits.length ? "second" : "first";

  async function accept() {
    await apply(mentor ? { op: "mentor", starter: ally.id } : { op: "recruit", starter: ally.id, loadout });
    close();
  }

  if (confirm === ally.id) return <Dialog key="confirm"
    title={(mentor ? "Choose " : "Recruit ") + leader.name + "?"} busy={busy} onClose={() => ask("")}>
    <div className="em-stack">
      <p>{mentor ? "You can choose one mentor this chapter. Your alliance choices are unchanged."
        : "This is your " + position + " alliance."} {commander.name} keeps every loadout.
        Switch back for free between duels.</p>
      <p>{ally.name} becomes active. Add {missing} missing nonbasic {missing === 1 ? "card" : "cards"} to your collection.
        Shared cards grant no duplicate gold. Your expedition stays open.</p>
      {plan?.available ? <p>{loadout === "Siege"
        ? <>Start with <strong>Siege</strong> and keep {99 - plan.spells - plan.lands} of your 99 library cards. Field holds the full ally deck.</>
        : <>Start with <strong>Field</strong>, the full ally deck. Siege keeps {99 - plan.spells - plan.lands} of your current library cards.</>}
        {" "}Switch for free between duels.</p>
        : <p>Start with <strong>Field</strong>, {nextName}’s complete deck.</p>}
      <div className="em-actions">
        <button type="button" className="em-quiet" disabled={busy} onClick={() => ask("")}>Go back</button>
        <button type="button" className="em-primary" disabled={busy} onClick={() => void accept()}>
          {mentor ? "Choose mentor & lead" : "Recruit & lead"}
        </button>
      </div>
    </div>
  </Dialog>;

  return <Dialog title={mentor ? "Choose a mentor" : "Choose an ally"} onClose={close} wide>
    <div className="em-stack em-mission">
      <p>{mentor
        ? "Choose one mentor of your starting color. Their deck joins your collection without spending an alliance."
        : "Choose your " + position + " two-color ally, or stay with " + commander.name.split(",")[0] + " for now."}
        {" "}Your existing decks and loadouts stay saved.</p>
      <div className="em-allies" role="group" aria-label={mentor ? "Available mentors" : "Available allies"}>
        {options.map(option => {
          const card = catalog.cards[option.deck.commander];
          return <button className="em-ally-choice" key={option.id} type="button" aria-pressed={option.id === ally.id}
            aria-label={card.name} onClick={() => { if (option.id !== ally.id) setGradual(true); choose(option.id); }}>
            <CardArt card={card} />
            <span><strong>{card.name}</strong><Identity card={card} />
              <small>{option.archetype ?? option.name} <Bracket starter={option} /></small></span>
          </button>;
        })}
      </div>
      <div className="em-alliance-plans">
        <div>
          <span className="em-kicker">{state.selected} · Current plan</span>
          <CardLink card={commander} /><p>{active.plan}</p>
        </div>
        <div>
          <span className="em-kicker">{mentor ? "Mentor · " + colorNames(leader.colors)
            : mono ? "New commander · Adds " + added : "New commander · " + colorNames(leader.colors)}</span>
          <CardLink card={leader} /><p>{ally.plan}</p>
          <Signatures catalog={catalog} starter={ally} />
          <button className="em-link" type="button" onClick={() => setInspect(true)}>
            {ally.reserves.length ? "Review deck & reserves" : "Review full deck"}
          </button>
        </div>
      </div>
      {!mentor && !mono && <p className="em-hint">
        Field uses the complete ally deck. To try a gradual Siege rebuild, first switch to a one-color leader.
      </p>}
      <AllianceLoadouts catalog={catalog} plan={plan} gradual={gradual} setGradual={setGradual}>
        <LibraryChange catalog={catalog} current={current} next={ally.deck} />
      </AllianceLoadouts>
    </div>
    <div className="em-row em-confirm">
      <span className="em-hint">{mentor ? "One mentor" : "Alliance " + (state.recruits.length + 1) + " of 2"} · Free between duels</span>
      <div className="em-actions">
        <button type="button" className="em-quiet" onClick={close}>Not now</button>
        <button type="button" className="em-primary" onClick={() => ask(ally.id)}>
          {mentor ? "Choose " + nextName : "Recruit " + nextName + " · " + loadout}
        </button>
      </div>
    </div>
    {inspect && <StarterCards catalog={catalog} starter={ally} onClose={() => setInspect(false)} />}
  </Dialog>;
}

function InvitationRow({ catalog, kind, options, second, disabled, open }: {
  catalog: Catalog; kind: Invitation; options: Starter[]; second?: boolean; disabled: boolean; open: () => void;
}) {
  const mentor = kind === "mentor";
  const names = options.map(s => catalog.cards[s.deck.commander].name.split(",")[0]);
  return <div className="em-row em-invitation">
    <div className="em-ally-offer">
      <span>{options.map(s => <CardArt key={s.id} card={catalog.cards[s.deck.commander]} />)}</span>
      <div>
        <h3>{mentor ? "Try another plan in your color" : second ? "Meet your second ally" : "Bring in a second color"}</h3>
        <p>{names.join(" or ")} · {mentor ? "One free mentor" : "Free alliance"}</p>
      </div>
    </div>
    <button type="button" className={mentor ? "em-quiet" : "em-primary"} disabled={disabled}
      aria-haspopup="dialog" onClick={open}>
      {mentor ? (options.length > 1 ? "Meet your mentors" : "Meet your mentor") : "Review allies"} <Icon name="arrow" size={16} />
    </button>
  </div>;
}

export function Alliance(props: Props) {
  const { catalog, state, busy, apply, go } = props;
  const [open, setOpen] = useState<Invitation | null>(null);
  const recruits = state.recruits ?? [];
  const leaders = [...new Set([state.origin ?? state.starter, ...(state.mentor ? [state.mentor] : []), ...recruits])];
  const mentors = (state.mentor_choices ?? []).map(id => catalog.starters[id]).filter(Boolean);
  const allies = (state.alliance_choices ?? []).map(id => catalog.starters[id]).filter(Boolean);
  const active = catalog.starters[state.starter];
  const blocked = busy || Boolean(state.pending);
  const invite = !state.complete && !state.pending;
  const options = open === "mentor" ? mentors : allies;
  if (state.active || (leaders.length < 2 && !(invite && (mentors.length || allies.length)))) return null;
  return <section className="em-alliance" aria-label="Alliance at the refuge">
    <div className="em-row">
      <span className="em-kicker"><Icon name="shield" size={16} /> {catalog.refuge} · Commanders</span>
      <span className="em-hint">{state.mentor ? "Mentor joined · " : ""}{recruits.length} of 2 alliances</span>
    </div>
    {leaders.length > 1 && <>
      <p>Choose who leads the next {state.complete ? "practice duel" : "duel"}. Each commander keeps separate loadouts.
        {!state.complete && " Future packs follow the active leader."}</p>
      <div className="em-allies em-leaders" role="group" aria-label="Campaign commanders">
        {leaders.map(id => {
          const entry = catalog.starters[id];
          const card = catalog.cards[entry.deck.commander];
          const title = id === state.origin ? "Original" : id === state.mentor ? "Mentor" : "Ally";
          return <button key={id} className="em-ally-choice" type="button" aria-pressed={id === state.starter}
            aria-label={"Lead with " + card.name} disabled={blocked || id === state.starter}
            onClick={() => void apply({ op: "lead", starter: id })}>
            <CardArt card={card} /><span><strong>{card.name.split(",")[0]}</strong><Identity card={card} short />
              <small>{title} · {id === state.starter ? "Leading" : "Switch for free"}</small></span>
          </button>;
        })}
      </div>
      <ChooseBuild {...props} />
    </>}
    <div className="em-row em-leader-current">
      <b>{active.name} · {state.selected}</b>
      <button className="em-link" type="button" disabled={busy}
        onClick={() => go(state.pending ? "rewards" : "deck")}>
        {state.pending ? "Claim cards before switching" : leaders.length > 1 ? "Manage loadouts" :
          "Prepare with " + catalog.cards[active.deck.commander].name.split(",")[0]}
      </button>
    </div>
    {invite && mentors.length > 0 && <InvitationRow catalog={catalog} kind="mentor" options={mentors}
      disabled={blocked} open={() => setOpen("mentor")} />}
    {invite && allies.length > 0 && <InvitationRow catalog={catalog} kind="recruit" options={allies}
      second={recruits.length > 0} disabled={blocked} open={() => setOpen("recruit")} />}
    {invite && !allies.length && recruits.length < 2 && state.step < (recruits.length ? 6 : 3) &&
      <p className="em-hint">The {recruits.length ? "second" : "first"} alliance opens after expedition {recruits.length ? 5 : 2}.</p>}
    {open && invite && options.length > 0 && <Recruit {...props} kind={open} options={options} close={() => setOpen(null)} />}
  </section>;
}
