import { useLayoutEffect, useRef } from "react";
import { perspectiveDistance, pitch, tableSurface } from "./boardLayout";
import type { World } from "./worlds";

// These are public paint-worker bytes only. Never read the composited
// canvas, which can contain a player's hand or an old inspection target.
type Surface = { world: World; width: number; bytes: ArrayBuffer };
let last: Surface | undefined;
export function retainTerrain(surface: Surface) { last = surface; }

export function TerrainBridge({world,perspective=true}:{world?:World;perspective?:boolean}) {
  const ref=useRef<HTMLCanvasElement>(null);
  const surface=last?.world===world ? last : undefined;
  useLayoutEffect(()=>{
    const node=ref.current, box=node?.parentElement;
    if (!node || !box || !surface) return;
    const context=node.getContext("2d", {alpha:false});
    if (!context) return;
    context.putImageData(new ImageData(new Uint8ClampedArray(surface.bytes),surface.width),0,0);
    // Same table plane and camera as the live scene. The worker's first
    // row is at the near edge. CSS covers the warm-up without a second GL context.
    const fit=()=>{
      const width=box.clientWidth, height=box.clientHeight;
      if(!width||!height)return;
      const surface=tableSurface({width,height},perspective);
      const k=perspective ? Math.tan(pitch)/perspectiveDistance(height) : 0;
      const y=surface.y+surface.height-height*.5;
      const sy=-surface.height/height;
      const w=1-k*y;
      node.style.transform="matrix3d("+[
        surface.width/width,0,0,0,
        -width*.5*k*sy,sy*(1-height*.5*k),0,-k*sy,
        0,0,1,0,
        surface.x+width*.5*(w-1),y+height*.5*w,0,w,
      ].join(",")+")";
    };
    fit();
    const observer=new ResizeObserver(fit);
    observer.observe(box);
    return ()=>observer.disconnect();
  },[surface,perspective]);
  if (!surface) return null;
  return <canvas ref={ref} data-terrain-bridge={world} aria-hidden="true"
    width={surface.width} height={Math.round(surface.width/1.6)}
    style={{position:"absolute",inset:0,width:"100%",height:"100%",pointerEvents:"none",zIndex:-1,
      transformOrigin:"0 0",filter:"brightness(.76)"}}/>;
}
