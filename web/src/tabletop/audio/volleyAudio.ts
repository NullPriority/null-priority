import type { Volley } from "../../useLoopPlayback";
import { directImpact } from "./effects.ts";
import type { Instruments } from "./instruments.ts";

// The engine has already confirmed these hits. Schedule the same absolute
// times as the particles, independently of how often React can paint.
const lead = 240;
export function volleyWindow(hits: Volley["hits"], cursor: number, elapsed: number) {
  const ready = [];
  while (cursor < hits.length && hits[cursor].at <= elapsed + lead) {
    const index = cursor++;
    const hit = hits[index];
    // A long browser stall must not play a burst of stale damage on return.
    if (hit.at < elapsed - (hit.first ? 110 : 36)) continue;
    const spacing = Math.min(hit.at - (hits[index - 1]?.at ?? -Infinity),
      (hits[index + 1]?.at ?? Infinity) - hit.at);
    const accent = hit.end ? 1 : hit.first ? .85 : index % 7 === 3 ? .66 : .48;
    const level = accent * Math.sqrt(Math.min(1, Math.max(0, spacing) / 106));
    ready.push({ index, hit, level, delay: Math.max(.003, (hit.at - elapsed) / 1000) });
  }
  const next = hits[cursor];
  return { ready, cursor, wait: next ? Math.max(12, next.at - elapsed - lead * .75) : undefined };
}

export function startVolley(rack: Instruments, volley: Volley, pan: (seat: string) => number) {
  let cursor = 0, timer: number | undefined;
  const group = Symbol("volley");
  function tick() {
    if (document.hidden || rack.ctx.state !== "running") return;
    const current = rack.ctx.currentTime;
    const batch = volleyWindow(volley.hits, cursor, performance.now() - volley.start);
    cursor = batch.cursor;
    for (const { index, hit, delay, level } of batch.ready) {
      directImpact(rack, current + delay, pan(hit.seat), "arc", hit.end ? 6 : 1, index, level, group);
    }
    if (batch.wait !== undefined) timer = window.setTimeout(tick, batch.wait);
  }
  tick();
  return { group, cancel() {
    window.clearTimeout(timer);
    rack.cancelUpcoming(group);
  } };
}
