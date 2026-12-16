import { pitch, perspectivePoint, screenToWorld, unprojectPoint, type BoardLayout, type Size } from "../boardLayout.ts";
import { obstructions, clearOf } from "./visitPath.ts";

const paired = new Set(["voyage","clock","glacier","rose","transit","orrery","eclipse","maple"]);
export const bothBanks=(world:string)=>paired.has(world);
export const crossTable=(world:string)=>["voyage","clock","glacier","rose","transit","jade","forge"].includes(world);

// Transform both projected rails back into the right bank's local space.
export function bankPoint(span:number,heading:number,f:number,y:number,z=0):[number,number,number] {
  const west = 1-f;
  return [-span*west*Math.cos(heading)-z*west*Math.sin(2*heading),y,
    -span*west*Math.sin(heading)+z*(f+west*Math.cos(2*heading))];
}

// In a pitched view, a line parallel to the bezel is slightly angled on the
// table. Fit in screen space first, then reconstruct that direction in 3D.
export function livingPlacement(layout: BoardLayout, size: Size, pitched: boolean, paired=false) {
  const {width:w, height:h} = size;
  if (w < 630 || h < 400) return;
  const channel = layout.guides.find(g=>g.river)?.from;
  const crossing = channel && (pitched ? perspectivePoint(channel,size,0) : channel);
  const occupied = obstructions(layout, size, pitched);
  for (const scale of [1, .86, .74, .64, .56, .46, .36, .28]) {
    const unit = Math.min(w / 1370, h / 820) * scale;
    for (const side of crossing || paired ? [1] : [1, -1]) {
      const x = side < 0 ? 67*unit : w - 67*unit;
      for (const cy of crossing ? [crossing.y/h] : [.46, .57, .33, .68, .22, .78]) {
        const y = cy*h;
        const extent = 310 * unit * Math.cos(pitch);
        if (y - extent < 36*unit || y + extent > h - 36*unit) continue;
        let free = true;
        for (let i = -6; i <= 6; i++) {
          if (!clearOf({x,y:y + i*extent/6}, occupied, 62*unit) || (paired && !clearOf({x:w-x,y:y+i*extent/6},occupied,62*unit))) { free = false; break; }
        }
        if (!free) continue;
        const at = (v:number) => screenToWorld(pitched ? unprojectPoint({x,y:v},size,0) : {x,y:v},size,0);
        const center = at(y), end = at(y + 30);
        const angle = Math.atan2(end[0] - center[0], end[2] - center[2]);
        return {x,y,unit,side,extent,angle,center};
      }
    }
  }
}
