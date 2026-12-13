import { unprojectPoint, type BoardLayout, type Size } from "../boardLayout";
import {clearOf,obstructions,scenery} from "./visitPath";

export function quietEdge(layout: BoardLayout, size: Size, turn: number, perspective:boolean, canvas:HTMLCanvasElement) {
  if (
    canvas.dataset.visitor ||
    size.width < 760 ||
    size.height < 480 ||
    layout.seats.some((s) => s.local && (s.seat.active || s.seat.priority))
  )
    return;
  // Compare the *projected* footprints, then return the matching floor
  // location. The right-hand ornament already owns the old favourite spot.
  const blocked=obstructions(layout,size,perspective).concat(scenery(canvas));
  const pad=Math.max(46,Math.min(3,size.height/830)*78);
  const heights=[.636,.716,.784,.254,.164];
  for(let i=0;i<heights.length;i++){
    const p={x:size.width*.888,y:size.height*heights[(turn+i)%heights.length]};
    if(p.x+pad>size.width || !clearOf(p,blocked,pad))continue;
    return perspective?unprojectPoint(p,size,0):p;
  }
}
