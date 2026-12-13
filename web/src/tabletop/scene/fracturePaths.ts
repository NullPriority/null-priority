import { Vector3 } from "three";
import { pacing } from "../motion/effectLibrary";
import type { Act } from "../motion/useResolution";

type Segment = { from: Vector3; to: Vector3; start: number; end: number; width: number };

// The order of the fracture is fixed for a resolution. Each affected
// card joins the closest branch which has already reached its source.
// All points stay beneath the face of a card, even when a slab is tapped.
export function fracturePaths(act: Act): Segment[] {
  if (act.plan.family !== "sweep") return [];
  const paths: Segment[] = [];
  const origin = new Vector3(act.focus.x, .28, act.focus.z);
  const tips = [{ position:origin, delay:0 }];
  let state = (act.nonce * 31 + 991) | 0;
  const next = () => ((state = (Math.imul(state,1664525)+1013904223)>>>0) / 4294967296);
  for (const mark of act.marks.slice(0, pacing.maxRows).sort((a,b) => a.delay-b.delay)) {
    const goal = new Vector3(mark.position.x, .28, mark.position.z);
    let root = tips[0];
    for (const tip of tips) {
      if (mark.delay - tip.delay < 66) continue;
      if (tip.position.distanceToSquared(goal) < root.position.distanceToSquared(goal)) root = tip;
    }
    const distance = goal.distanceTo(root.position);
    if (distance < 1) continue;
    const count = Math.min(16, Math.max(5, Math.ceil(4 * distance / act.scale)));
    const normal = new Vector3(goal.z-root.position.z,0,root.position.x-goal.x).normalize();
    const reach = Math.min(mark.width * .39, distance * .16);
    let from = root.position;
    const duration = mark.delay - root.delay;
    for (let i = 1; i <= count; i++) {
      const u = i/count;
      const to = root.position.clone().lerp(goal,u);
      to.addScaledVector(normal, reach * (next()-.5) * Math.sin(u*Math.PI));
      const start = root.delay + duration * (i-1)/count;
      const end = root.delay + duration * u;
      const width = (.006 + .008 * next()) * act.scale;
      paths.push({from,to,start,end,width});
      if (i%4===2 && i<count) {
        const spur = to.clone().addScaledVector(normal,(next()>.5?-1:1)*reach*(.48+next()));
        spur.lerp(goal,.075);
        paths.push({from:to,to:spur,start:end,end:end+45,width:width*.58});
      }
      from=to;
    }
    tips.push({position:goal,delay:mark.delay});
  }
  return paths;
}
