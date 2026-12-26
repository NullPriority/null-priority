import type { JsonValue } from "../generated/protocol";
import { asJsonRecord as record } from "../jsonRecord.ts";
import type { ProjectedView } from "../protocol";
import type { VisibleFace } from "./types.ts";

export function computeVisibleFaces(
  view: ProjectedView,
  reset: boolean,
  priorVisible?: ReadonlyMap<string, VisibleFace>,
): Map<string, VisibleFace> {
  const result = new Map<string, VisibleFace>();
  const field = new Set<string>();
  const ownSeat = view.principal.startsWith("pilot:") ? view.principal.slice("pilot:".length) : null;
  function add(card: Record<string, JsonValue>, seat: string, options: Pick<VisibleFace, "fromPack" | "publicTop" | "ownHand"> = {}) {
    if (typeof card.id !== "string" || typeof card.cid !== "string" || card.n === "?" || card.fd || card.phased_out) return;
    const token = card.tok ? view.tokenArt?.[card.id] : undefined;
    const prior = !reset ? priorVisible?.get(card.id) : undefined;
    const printing = card.printing ? JSON.stringify(card.printing) : undefined;
    if (!card.tok || token) result.set(card.id, {
      face: Number(card.face ?? 0), seat: typeof card.owner === "string" ? card.owner : seat,
      oracle: card.cid, token, printing, ...options,
      exposure: prior?.oracle === card.cid && prior.face === Number(card.face ?? 0) && prior.printing === printing
        ? prior.exposure : view.packetNumber,
    });
  }
  for (const [seat, player] of Object.entries(record(view.state.players))) {
    const seats = record(player);
    for (const zone of [seats.bf, seats.cmd, seats.gy, seats.ex, ...(seat === ownSeat ? [seats.hand] : [])]) {
      if (!Array.isArray(zone)) continue;
      for (const value of zone) {
        const card = record(value);
        add(card, seat, { ownHand: zone === seats.hand });
        if (zone === seats.bf && typeof card.id === "string" && result.has(card.id)) field.add(card.id);
      }
    }
    for (const zone of [seats.known_top, seats.known_hand]) {
      if (!Array.isArray(zone)) continue;
      for (const [index, value] of zone.entries()) {
        const card = record(value);
        if (typeof card.id === "string" && !result.has(card.id)) add(card, seat, {
          fromPack: zone === seats.known_top,
          publicTop: zone === seats.known_top && index === 0 && seats.public_top === true,
        });
      }
    }
  }
  if (Array.isArray(view.state.stack)) for (const value of view.state.stack) {
    const card = record(value);
    if (typeof card.ctl === "string") add(card, card.ctl);
    // A public ability's portrait is its still-visible source. Never look
    // up a card by label or infer a private source from the deck manifest.
    if (typeof card.id !== "string" || !result.has(card.id)
        || (card.kind !== "triggered_ability" && card.kind !== "activated_ability")) continue;
    const trace = record(card.trace);
    const ref = record(trace.source).ref;
    if (typeof ref !== "string" || !field.has(ref) || trace.copied) continue;
    const source = result.get(ref);
    if (source && source.oracle === card.cid && source.face === Number(card.face ?? 0)) {
      result.set(card.id, { ...source, sourceRef: ref });
    }
  }
  if (Array.isArray(view.decision?.ctx.preview_cards)) for (const value of view.decision.ctx.preview_cards) {
    const card = record(value);
    if (typeof card.artwork_seat === "string" && typeof card.id === "string" && !result.has(card.id)) {
      add(card, card.artwork_seat, { fromPack: true });
    }
  }
  return result;
}
