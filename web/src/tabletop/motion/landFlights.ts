import { list, record } from "../../choices";
import type { BoardPrint } from "../../MatchArtwork";
import type { BoardMotion } from "./planCues";
import type { ZoneCue } from "./planZoneMotion";
import type { Fan } from "./fanTravel";

// Cold WebP decoding can span multiple public priority packets. Discard
// abandoned cues after this budget even if the same permanent is still there.
export const landArtWait = 5000;

type Land = Extract<ZoneCue, {kind:"land"}>;
type WaitingLand = {
  cue: Land; identity: string; source?: DOMRect; fan?: Fan; marker: HTMLElement; deadline: number;
};
type Origin = {motion: BoardMotion; sources: Map<string, DOMRect>; fans: Map<string, Fan>};

function publicLand(motion: BoardMotion, cue: Land, edition: string) {
  const player = record(record(motion.view.state.players)[cue.seat]);
  const face = list(player.bf).map(record).find(card => card.id === cue.ref);
  if (!face || face.fd || face.phased_out || !face.n || face.n === "?" || player.in === 0 || player.in === false) return;
  return JSON.stringify([edition, cue.seat, cue.ref, face.cid, face.n, face.face ?? 0]);
}

// A play and its first chapter are separate public updates. Keep only the
// public landing identity and screen origin while that face is decoding.
// Never replay the intervening decisions, events or prior game snapshot.
export class LandFlights {
  private waiting = new Map<string, WaitingLand>();

  clear() {
    for (const entry of this.waiting.values()) entry.marker.remove();
    this.waiting.clear();
  }

  add(layer: HTMLElement, cue: Land, previous: Origin, motion: BoardMotion, edition: string, now: number) {
    const identity = publicLand(motion, cue, edition);
    if (!identity || this.waiting.has(cue.ref) || this.waiting.size >= 4) return;
    const count = (m: BoardMotion) => record(record(m.view.state.players)[cue.seat]).hand_n;
    const before = count(previous.motion);
    const remote = cue.origin === "arrival" && typeof before === "number" && count(motion) === before - 1;
    const marker = layer.ownerDocument.createElement("span");
    marker.hidden = true;
    marker.dataset.landingDestination = cue.ref;
    marker.dataset.waitingLand = "";
    layer.append(marker);
    this.waiting.set(cue.ref, {cue, identity, marker, deadline:now+landArtWait, source:previous.sources.get(cue.ref),
      fan:remote ? previous.fans.get(cue.seat) : undefined});
  }

  ready(motion: BoardMotion, edition: string, matched: ReadonlyMap<string, BoardPrint> | undefined, now: number) {
    const ready: WaitingLand[] = [];
    for (const [ref, entry] of this.waiting) {
      const current = matched?.get(ref);
      if (now <= entry.deadline && entry.identity === publicLand(motion, entry.cue, edition) && !(current?.pending && current.withheld)) {
        if (current?.pending) continue;
        ready.push(entry);
      }
      entry.marker.remove();
      this.waiting.delete(ref);
    }
    return ready;
  }
}
