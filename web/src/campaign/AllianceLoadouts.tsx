import { useState, type ReactNode } from "react";
import { Icon } from "./CampaignIcons";
import { CardLink } from "./Collection";
import type { Bridge, Catalog, Controls } from "./types";

function SwapList({ catalog, plan }: { catalog: Catalog; plan: Bridge }) {
  return <div className="em-siege-swaps">
    <small>Copies</small><small>Coming out</small><span /><small>Coming in</small>
    {plan.swaps.map((row, index) => <div key={index}>
      <span>{row.count} ×</span>
      <CardLink card={catalog.cards[row.out]} /><Icon name="arrow" size={15} />
      <CardLink card={catalog.cards[row.in]} />
    </div>)}
  </div>;
}

function Retained({ plan }: { plan: Bridge }) {
  return <>Keep {99 - plan.lands - plan.spells} of the 99 library cards from your original {plan.origin_slot} loadout.
    Change {plan.lands} {plan.lands === 1 ? "land" : "lands"} and {plan.spells} {plan.spells === 1 ? "spell" : "spells"}.</>;
}

export function AllianceLoadouts({ catalog, plan, children }: {
  catalog: Catalog; plan?: Bridge; children: ReactNode;
}) {
  const [gradual, setGradual] = useState(false);
  if (!plan) return children;
  if (!plan.available) return <>
    <p>Field uses the full kit. {plan.reason || "A gradual rebuild is unavailable for this deck."}</p>
    {children}
  </>;
  return <section className="em-loadout-options em-stack">
    <h3>Two decks for your new commander</h3>
    <p>Field starts active. Switch to Siege for free at the refuge to keep more of your original build.</p>
    <div className="em-inline" role="group" aria-label="Compare ally loadouts">
      <button type="button" className="em-quiet" aria-pressed={!gradual} onClick={() => setGradual(false)}>Field · Full kit</button>
      <button type="button" className="em-quiet" aria-pressed={gradual} onClick={() => setGradual(true)}>Siege · Gradual change</button>
    </div>
    {gradual ? <section className="em-library-change" aria-label="Siege changes">
      <p><Retained plan={plan} /></p>
      <SwapList catalog={catalog} plan={plan} />
    </section> : children}
  </section>;
}

export function ChooseBuild({ catalog, state, apply, busy }: Controls) {
  const plan = state.bridges?.[state.starter];
  if (!plan || state.starter === state.origin || state.active || state.pending) return null;
  if (!plan.available) return <p>{plan.reason || "A gradual rebuild was unavailable. Your full kit is ready."}</p>;
  const gradual = state.selected === "Siege";
  const name = gradual ? "Field" : "Siege";
  return <div className="em-build-switch">
    <div>
      <strong>Siege · Gradual change</strong>
      <p><Retained plan={plan} /></p>
      <details><summary>Review original swaps</summary><SwapList catalog={catalog} plan={plan} /></details>
    </div>
    <button type="button" className="em-quiet" disabled={busy}
      onClick={() => void apply({ op: "select_loadout", name })}>Use {name} loadout</button>
  </div>;
}
