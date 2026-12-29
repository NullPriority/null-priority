import { useState, type FormEvent } from "react";
import type { Guest } from "../api";
import { ServiceNotices } from "../ServiceNotices";
import { CardLink, Dialog } from "./Collection";
import { Icon } from "./CampaignIcons";
import { Identity, initialLeaders, StarterCards, StarterGallery } from "./StarterGallery";
import { PreviewPack } from "./PreviewPack";
import type { Apply, Catalog } from "./types";
import "./entry.css";

type Props = {
  catalog: Catalog; guest: Guest | null; apply: Apply; busy: boolean; replacing: boolean; onBack?: () => void;
};
export function CampaignEntry({ catalog, guest, apply, busy, replacing, onBack }: Props) {
  const [id, setId] = useState(() => initialLeaders(catalog)[0].id);
  const [inspect, setInspect] = useState(false);
  const [name, setName] = useState("Traveler");
  const [confirm, setConfirm] = useState(false);
  const chosen = catalog.starters[id];
  const commander = catalog.cards[chosen.deck.commander];
  const start = () => void apply({ op: "new", starter: id, ...(replacing ? { confirm: true } : {}) }, name);
  function submit(event: FormEvent) {
    event.preventDefault();
    if (replacing) setConfirm(true);
    else start();
  }
  return <div className="em-entry">
    <div className="em-hero">
      <div>
        <span className="em-kicker"><Icon name="compass" /> Commander Campaign · Chapter I</span>
        <h1>{catalog.chapter}</h1>
        <p>Two towns call for help. You can save one. Each fallen town strengthens the enemy deck.
          Win cards, rebuild your deck and reclaim the frontier.</p>
        <span className="em-hero-facts">Solo Commander <i /> Six expeditions <i /> One final siege</span>
      </div>
      <PreviewPack catalog={catalog} starter={chosen.id} />
    </div>
    <div className="em-entry-layout">
      <StarterGallery catalog={catalog} chosen={chosen} onSelect={setId} busy={busy} />
      <form className="em-entry-form" onSubmit={submit}>
        <div className="em-chosen" aria-live="polite">
          <div className="em-row"><span className="em-kicker">{chosen.name}</span><Identity card={commander} /></div>
          <h2>{commander.name}</h2>
          <p>{chosen.plan}</p>
          {catalog.initial_starters && <p className="em-ally-hint">{commander.colors.length === 1
            ? "After two expeditions, you can recruit an ally to add a second color."
            : "Start with both colors. This advanced route skips recruitment."}</p>}
          <small>100 cards · {chosen.reserves.length} reserves · {catalog.rules.life} life</small>
          <div className="em-inline">
            <CardLink card={commander}>Inspect commander</CardLink>
            <button type="button" className="em-link" aria-haspopup="dialog"
              onClick={() => setInspect(true)}><Icon name="deck" size={16} /> Deck &amp; reserves</button>
          </div>
        </div>
        <div className="em-start-strip">
          {guest ? <span>Playing as <strong>{guest.display_name}</strong></span>
            : <label>Guest name<input value={name} autoComplete="nickname" required maxLength={40} disabled={busy}
              onChange={event => setName(event.target.value)} /></label>}
          <button type="submit" className="em-primary" disabled={busy || (!guest && !name.trim())}>
            {busy ? "Preparing…" : replacing ? "Start new chapter" : "Begin campaign"} <Icon name="arrow" />
          </button>
          <p>{guest ? "Progress saves automatically. Multiplayer decks stay separate."
            : "Your guest save stays in this browser. Link a sign-in method before switching devices."}</p>
          {onBack && <button type="button" className="em-quiet" onClick={onBack} disabled={busy}>Keep current campaign</button>}
        </div>
      </form>
    </div>
    {!guest && <ServiceNotices entry />}
    {inspect && <StarterCards catalog={catalog} starter={chosen} onClose={() => setInspect(false)} />}
    {confirm && <Dialog title="Replace your current chapter?" onClose={() => setConfirm(false)} busy={busy}>
      <p>Starting with {commander.name} replaces this campaign’s map, cards, gold and loadouts.
        Your multiplayer decks are unaffected.</p>
      <div className="em-actions"><button type="button" className="em-quiet" disabled={busy}
        onClick={() => setConfirm(false)}>Keep current save</button>
        <button type="button" className="em-primary" disabled={busy} onClick={() => { setConfirm(false); start(); }}>
          Replace campaign</button></div>
    </Dialog>}
  </div>;
}
