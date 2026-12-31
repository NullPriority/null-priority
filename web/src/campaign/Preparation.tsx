import { useEffect, useMemo, useRef, useState } from "react";
import { DeckEditor } from "../DeckEditor";
import { Icon } from "./CampaignIcons";
import { CardArt, CardLink, CardText, Dialog, roles } from "./Collection";
import { changes, counts, editor, inventory, possibleCuts, swap } from "./deck";
import type { Card, Controls, Deck, Role, Slot } from "./types";
import "./preparation.css";

type Props = Controls & { onDirty: (dirty: boolean) => void; recent: string[] };
type Selection = { deck: Deck; flex: string[] };

function Compare({ left, right, onConfirm, onClose }: {
  left: Card; right: Card; onConfirm: () => void; onClose: () => void;
}) {
  return <Dialog title="Review substitution" onClose={onClose} wide>
    <div className="em-compare">{[left, right].map((card, i) =>
      <div className="em-stack" key={card.id}><b className="em-kicker">{i ? "In" : "Out"} · {roles[card.role]}</b>
        <CardArt card={card} /><CardText card={card} /></div>)}</div>
    <div className="em-actions">
      <span className="em-hint">100 cards after swap</span>
      <button type="button" className="em-quiet" onClick={onClose}>Cancel</button>
      <button type="button" className="em-primary" onClick={onConfirm}><Icon name="swap" /> Swap cards</button>
    </div>
  </Dialog>;
}

export default function Preparation({ catalog, state, apply, busy, onDirty, recent }: Props) {
  const saved = state.loadouts[state.selected];
  const [draft, setDraft] = useState<Selection>(saved);
  const [slot, setSlot] = useState<Slot>(state.selected);
  const [undo, setUndo] = useState<Selection[]>([]);
  const [outgoing, setOutgoing] = useState("");
  const [incoming, setIncoming] = useState("");
  const [query, setQuery] = useState("");
  const [compare, setCompare] = useState("");
  const [all, setAll] = useState(false);
  const [restore, setRestore] = useState(false);
  const [message, setMessage] = useState("");
  const reserves = useRef<HTMLElement>(null);
  const { deck, flex } = draft;
  const rows = useMemo(() => editor(catalog, deck, flex), [catalog, deck, flex]);
  const delta = changes(saved.deck, deck);
  const dirty = Boolean(delta.length || deck.name !== saved.deck.name ||
    saved.flex.length !== flex.length || flex.some(id => !saved.flex.includes(id)));
  useEffect(() => { onDirty(dirty); }, [dirty, onDirty]);
  useEffect(() => () => onDirty(false), [onDirty]);
  const current = counts(catalog, deck);
  const initial = counts(catalog, saved.deck);
  const pool = inventory(catalog, state, deck);
  const fresh = new Set([...recent, ...state.packs.filter(pack => state.last_result?.packs.includes(pack.id))
    .flatMap(pack => pack.cards.filter(c => c.new && !c.converted).map(c => c.id))]);
  const filtered = pool.filter(({ card, compatible }) =>
    (compatible || all) && [card.name, card.type_line, roles[card.role]].some(text => text.toLowerCase().includes(query.trim().toLowerCase())))
    .sort((a, b) => Number(fresh.has(b.card.id)) - Number(fresh.has(a.card.id)));
  function update(next: Selection) {
    setUndo(history => [...history.slice(-99), draft]);
    setDraft(next);
  }
  const suggested = compare ? possibleCuts(catalog, deck, flex, compare) : [];
  function prepare(id: string) {
    setOutgoing(id);
    setMessage("Choose the reserve card to bring in for " + catalog.cards[id].name + ".");
    reserves.current?.focus();
  }
  function stage() {
    const next = swap(deck, outgoing, incoming);
    update({ deck: next, flex: flex.filter(id => Boolean(next.cards[id])) });
    setMessage(catalog.cards[incoming].name + " replaces " + catalog.cards[outgoing].name + ". Save the loadout to use it.");
    setIncoming("");
    setOutgoing("");
  }
  function flag(id: string) {
    update({ deck, flex: flex.includes(id) ? flex.filter(key => key !== id) : [...flex, id] });
  }
  function inspector(name: string) {
    const id = rows.cardRefs[name];
    const card = catalog.cards[id];
    return <div className="em-stack em-deck-selection">
      <CardArt card={card} />
      <CardText card={card} />
      {id === deck.commander ? <p>Your commander stays with this chapter.</p> : <>
        <button type="button" className="em-primary" aria-pressed={id === outgoing} disabled={busy}
          onClick={() => prepare(id)}>Swap out {name}</button>
        <label className="em-check"><input type="checkbox" checked={flex.includes(id)} disabled={busy}
          onChange={() => flag(id)} /> Mark flexible</label>
      </>}
    </div>;
  }
  return <div className="em-stack em-preparation">
    <section className="em-panel em-stack">
      <div className="em-row">
        <div><span className="em-kicker">Active loadout · {state.selected}</span><h2>Prepare your deck</h2></div>
        <div className="em-inline" role="group" aria-label="Active loadout">
          {(["Field", "Siege", "Boss"] as Slot[]).map(name =>
            <button type="button" key={name} className="em-quiet" aria-pressed={state.selected === name}
              disabled={busy || dirty || state.selected === name} title={state.loadouts[name].deck.name}
              onClick={() => void apply({ op: "select_loadout", name })}>{name}</button>)}
        </div>
      </div>
      <div className="em-composition" aria-label="Cards in each role">
        {(Object.keys(roles) as Role[]).filter(role => role !== "commander").map(role => {
          const diff = (current[role] ?? 0) - (initial[role] ?? 0);
          return <span key={role}><small>{roles[role]}</small><b>{current[role] ?? 0}
            {!!diff && <small> {diff > 0 ? "+" : ""}{diff}</small>}</b></span>;
        })}
      </div>
      <p>Select a library card to swap it for an owned reserve. Mark likely cuts as flexible, then filter by that tag.
        Each card counts toward one primary role.</p>
      {flex.length > 0 && <div className="em-inline">
        <b>Flexible</b>{flex.map(id => <button type="button" key={id} className="em-link"
          onClick={() => prepare(id)}>{catalog.cards[id].name}</button>)}
      </div>}
    </section>
    <section className="em-draft em-panel">
      <div className="em-inline">
        <label>Deck name<input maxLength={100} value={deck.name} disabled={busy}
          onChange={event => setDraft({ deck: { ...deck, name: event.target.value }, flex })} /></label>
        <label>Save to<select value={slot} disabled={busy} onChange={event => setSlot(event.target.value as Slot)}>
          <option>Field</option><option>Siege</option><option>Boss</option>
        </select></label>
        <button type="button" className="em-primary" disabled={busy || !deck.name.trim() || (!dirty && state.selected === slot)}
          onClick={() => {
            if (slot !== state.selected && !window.confirm("Replace the " + slot + " loadout with this deck?")) return;
            void apply({ op: "save_loadout", name: slot, deck: { ...deck, name: deck.name.trim() }, flex });
          }}>Save &amp; use {slot}</button>
        <button type="button" className="em-quiet" disabled={busy || !undo.length} onClick={() => {
          setDraft(undo.at(-1)!);
          setUndo(undo.slice(0, -1));
          setOutgoing("");
          setMessage("Last change undone.");
        }}>Undo</button>
        <button type="button" className="em-link" disabled={busy} onClick={() => setRestore(true)}>Restore starter</button>
      </div>
      {dirty && <div className="em-inline"><strong>Unsaved changes</strong>
        {delta.map(({ id, delta }) => <span key={id} data-in={delta > 0}>{delta > 0 ? "+" : ""}{delta} {catalog.cards[id].name}</span>)}
        <button type="button" className="em-link" disabled={busy} onClick={() => {
          setDraft(saved); setUndo([]); setOutgoing(""); setMessage("");
        }}>Discard changes</button>
      </div>}
      <p role="status">{message || (dirty ? "Save this loadout to make it active." : "Your active loadout is saved.")}</p>
    </section>
    <div className="em-workspace">
      <section className="em-panel"><DeckEditor {...rows} browseControls deckFormat="commander"
        renderInspector={entry => inspector(entry.name)} /></section>
      <aside ref={reserves} tabIndex={-1} aria-label="Owned reserves" className="em-panel em-stack em-reserves">
        <h3>Owned reserves</h3>
        {outgoing ? <div><b>Out · {catalog.cards[outgoing].name}</b>
          <p>Select its replacement.</p><button type="button" className="em-link" onClick={() => {
            setOutgoing(""); setMessage("");
          }}>Cancel swap</button></div> : <p>Free basics are unlimited. Select a card from the deck to start a swap.</p>}
        <label>Find reserves<input type="search" value={query} onChange={event => setQuery(event.target.value)} /></label>
        {pool.some(row => !row.compatible) && <label className="em-check"><input type="checkbox"
          checked={all} onChange={event => setAll(event.target.checked)} /> Show off-color cards</label>}
        <ul className="em-reserve-list">{filtered.map(({ card, compatible, available }) =>
          <li key={card.id}><div><CardLink card={card} />
            <small>{fresh.has(card.id) && "New · "}{roles[card.role]} · {compatible ? card.basic ? "Unlimited" : available + " owned" : "Off-color"}</small></div>
            {compatible && !outgoing && <button type="button" className="em-quiet" disabled={busy}
              aria-label={"Compare " + card.name} onClick={() => setCompare(card.id)}>Compare</button>}
            {compatible && outgoing && card.id !== outgoing &&
              <button type="button" className="em-quiet" disabled={busy} aria-label={"Bring in " + card.name}
                onClick={() => setIncoming(card.id)}>Swap in</button>}
          </li>)}</ul>
        {!filtered.length && <p>No matching reserve cards.</p>}
      </aside>
    </div>
    {compare && <Dialog title={"Make room for " + catalog.cards[compare].name} onClose={() => setCompare("")}>
      <div className="em-stack">
        <CardText card={catalog.cards[compare]} />
        <h3>Possible replacements</h3>
        <p>Compare cards in the same role and cards you marked flexible. You can also pick any card in the editor.</p>
        {suggested.map(card => <div key={card.id} className="em-row">
          <div><CardLink card={card} /><p>{roles[card.role]} · {card.mv} mana{flex.includes(card.id) && " · Flexible"}</p></div>
          <button type="button" className="em-quiet" aria-label={"Compare with " + card.name} onClick={() => {
            setOutgoing(card.id); setIncoming(compare); setCompare("");
          }}>Compare</button>
        </div>)}
        {!suggested.length && <p>No similar cards in this deck. Select a card to swap out in the editor.</p>}
      </div>
    </Dialog>}
    {incoming && <Compare left={catalog.cards[outgoing]} right={catalog.cards[incoming]} onClose={() => setIncoming("")} onConfirm={stage} />}
    {restore && <Dialog title="Restore starter?" onClose={() => setRestore(false)} busy={busy}>
      <p>Replace {state.selected} with the original deck and clear its flexible marks. Your other loadouts and collection stay intact.</p>
      <div className="em-actions"><button type="button" className="em-quiet" disabled={busy} onClick={() => setRestore(false)}>Cancel</button>
        <button type="button" className="em-primary" disabled={busy}
          onClick={() => { setRestore(false); void apply({ op: "restore_starter" }); }}>Restore {state.selected}</button></div>
    </Dialog>}
  </div>;
}
