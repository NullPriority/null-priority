import {list, record} from "../choices.ts";
import type {JsonValue, LegalAction} from "../generated/protocol.ts";
import type {ProjectedView} from "../protocol.ts";

export type ResponseIntent = {
  source: string;
  name: string;
  identity: string;
  label: string;
  ability?: string;
  abilityText?: string;
  turn: number;
  table: string;
  stack: string;
};

function identity(card: ReturnType<typeof record>) {
  return JSON.stringify([card.id,card.cid,card.n,card.incarnation,card.face ?? 0]);
}
function stackKey(view: ProjectedView) {
  return JSON.stringify(list(view.state.stack).map(item => record(item).id));
}
function abilityText(card: ReturnType<typeof record>, ref:string) {
  return list(card.activation_rows).map(record).find(row=>row.ref===ref);
}

export function responseIntent(view: ProjectedView, table:string, value: JsonValue, ability?:string, label?:string): ResponseIntent | undefined {
  const card=record(value);
  const turn=Number(record(view.state.turn).seq);
  if (!view.principal.startsWith("pilot:") || !Number.isInteger(turn) || turn<1 || card.fd || !card.id || !card.n || card.n==="?") return;
  const def=typeof card.cid==="string" ? view.definitions[card.cid] : undefined;
  if(ability) {
    const row=abilityText(card,ability);
    if(!row || row.queueable === false || (row.queueable !== true && (row.sorcery_speed ||
      row.loyalty !== undefined || /Planeswalker/.test(String(card.t)) && /^[+−-]?\d+$/.test(String(row.cost))))) return;
  } else {
    const type=String(card.t ?? def?.t ?? "");
    const keywords=list(card.k ?? def?.k).map(k=>String(k).toLowerCase());
    if(!/\bInstant\b/.test(type) && !keywords.includes("flash") && card.flash !== true) return;
  }
  return {source:String(card.id), name:String(card.n), label:label ?? "Cast", ability,
    abilityText: ability ? String(abilityText(card, ability)?.text) : undefined,
    identity:identity(card),turn,table,stack:stackKey(view)};
}

// Keep only a reference to the intent. Never retain an offer, target or payment
// across projections. Revalidate before render and again at the point of use.
export function responseWindow(view:ProjectedView, table:string, intent:ResponseIntent){
  if(!view.principal.startsWith("pilot:") || table!==intent.table || record(view.state.turn).seq!==intent.turn) return;
  const seat=view.principal.slice(6);
  const player=record(record(view.state.players)[seat]);
  const card=list(intent.ability ? player.bf : player.hand).map(record).find(c=>c.id===intent.source);
  if(!card || card.fd || identity(card)!==intent.identity || (intent.ability && !abilityText(card,intent.ability))) return;
  if(intent.ability && String(abilityText(card, intent.ability)?.text)!==intent.abilityText) return;
  const decision=view.decision;
  const offers:LegalAction[]=decision?.actor===seat && decision.kind==="priority" && decision.cap
    ? decision.legal_actions.filter(action=>intent.ability
      ? action.action==="activate" && (action.source ?? action.card)===intent.source && action.ability===intent.ability
      : action.action==="cast" && action.card===intent.source) : [];
  return {card,offers,changed:intent.stack!==stackKey(view)};
}
