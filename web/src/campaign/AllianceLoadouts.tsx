import type { ReactNode } from "react";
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
  return <>Keep {99 - plan.lands - plan.spells} of the 99 library cards from your {plan.origin_slot} loadout at recruitment.
    Change {plan.lands} {plan.lands === 1 ? "land" : "lands"} and {plan.spells} {plan.spells === 1 ? "spell" : "spells"}.</>;
}

export function AllianceLoadouts({ catalog, plan, gradual, setGradual, children }: {
  catalog: Catalog; plan?: Bridge; gradual: boolean; setGradual: (on: boolean) => void; children: ReactNode;
}) {
  if (!plan) return children;
  if (!plan.available) return <>
    <p>Field uses the full kit. {plan.reason || "A gradual rebuild is unavailable for this deck."}</p>
    {children}
  </>;
  return <section className="em-loadout-options em-stack">
    <h3>Which deck will you take into battle?</h3>
    <p>Carry your build forward or try the ally’s full deck. You keep both and can switch for free.</p>
    <div className="em-inline" role="group" aria-label="Choose your ally’s starting deck">
      <button type="button" className="em-quiet" aria-pressed={gradual} onClick={() => setGradual(true)}>Siege · Gradual change</button>
      <button type="button" className="em-quiet" aria-pressed={!gradual} onClick={() => setGradual(false)}>Field · Full kit</button>
    </div>
    {gradual ? <section className="em-library-change" aria-label="Siege changes">
      <p><Retained plan={plan} /></p>
      <SwapList catalog={catalog} plan={plan} />
    </section> : children}
  </section>;
}

export function ChooseBuild({ catalog, state, apply, busy }: Controls) {
  const plan = state.bridges?.[state.starter];
  if (!plan || !state.recruits?.includes(state.starter) || state.active || state.pending) return null;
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
