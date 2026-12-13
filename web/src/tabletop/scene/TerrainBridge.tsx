import { useLayoutEffect, useRef, useState } from "react";
import { perspectiveDistance, pitch, tableSurface } from "./boardLayout";
import type { World } from "./worlds";
import { cachedPigment, type Pigment } from "./terrainPigment";

// A bridge is only for a previously displayed surface. A worker can
// finish before the first render and must not mount a second canvas.
const committed = new WeakSet<Pigment>();
export function retainTerrain(surface: Pigment) { committed.add(surface); }

export function TerrainBridge({world,perspective=true}:{world?:World;perspective?:boolean}) {
  const ref=useRef<HTMLCanvasElement>(null);
  const [prior] = useState(() => {
    const paint = cachedPigment(world);
    return paint && committed.has(paint) ? paint : undefined;
  });
  const surface = prior?.world === world ? prior : undefined;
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
