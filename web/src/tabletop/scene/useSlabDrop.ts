import { useFrame,useThree } from "@react-three/fiber";
import { useLayoutEffect,useRef } from "react";
import { Matrix4, Vector3, type Group, type Camera } from "three";
import { captionMask } from "./captionMask";
import { refreshHover } from "./refreshHover";
import { clamp } from "./atlas/motionMath.ts";
import { registerInbound, type Inbound } from "../motion/inbound";
import { type BoardLayout, type Size, type CardPlacement, pitch, perspectiveDistance, screenToWorld,
  unprojectPoint, placementFace, rectCenter, sceneArtworkKey } from "./boardLayout";

const ease=(t:number)=>t*t*(3-2*t);
type Track={mask?: ReturnType<typeof captionMask>;job:Inbound;node?:Group;time:number;last?:number;start:number;began:boolean;hit:boolean};
function reset(track:Track) {
  track.mask?.clear();
  track.mask=undefined;
  const node=track.node;
  if(!node)return;
  node.position.set(0,0,0);
  node.rotation.set(0,0,0);
  node.scale.setScalar(1);
  if(node.parent)node.parent.visible=true;
}
type Lease = { texture?:unknown; failed?:boolean };

// Evaluate the actual corners in camera space. A tall arc on a short field
// can otherwise disappear under the phase bar. Moving along camera-down
// keeps the size and perspective intact, and leaves both endpoints fixed.
function clearTop(node: Group, camera: Camera, point: Vector3, width: number, depth: number,
  face: number, viewportHeight: number, t: number, lift: number) {
  const blend = ease(clamp(t * 6)) * ease(clamp((1 - t) * 6));
  if (!blend || lift <= 0) return;
  node.updateWorldMatrix(true, false);
  const projection = camera.projectionMatrix.elements;
  const limit = 1 - 2 * Math.min(9, viewportHeight * .035) / viewportHeight;
  let overflow = -Infinity;
  for (let i = 0; i < 4; i++) {
    point.set(i & 1 ? width / 2 : -width / 2, face, i & 2 ? depth / 2 : -depth / 2)
      .applyMatrix4(node.matrixWorld).applyMatrix4(camera.matrixWorldInverse);
    const clipW = point.z * projection[11] + projection[15];
    overflow = Math.max(overflow, point.y - limit * clipW / projection[5]);
  }
  // Ease into the boundary so a grazing corner doesn't cause a hard stop.
  const down = overflow < 4 ? Math.max(0, overflow + 4) ** 2 / 16 : overflow;
  if (down > 0) node.position.addScaledVector(point.setFromMatrixColumn(camera.matrixWorld, 1),
    -Math.min(lift / Math.sin(pitch), down * blend));
}

// A drop changes the matrix of the same mesh that rests on the table. Only
// the original print stays at its source while a texture is being decoded.
export function useSlabDrop(layout:BoardLayout,size:Size,perspective:boolean,nodes:Map<string,Group>,
  textures:ReadonlyMap<string,Lease>){
  const canvas=useThree(s=>s.gl.domElement),invalidate=useThree(s=>s.invalidate);
  const camera=useThree(s=>s.camera);
  const active=useRef(new Map<string,Track>());
  const corner=useRef(new Vector3());
  const owner=canvas.ownerDocument.defaultView!;
  useLayoutEffect(()=>{
    const field=canvas.closest<HTMLElement>("#meridian-battlefield");
    if(!field)return;
    const end=registerInbound(field,job=>{
      const track={job,time:0,start:owner.performance.now(),began:false,hit:false};
      active.current.set(job.ref,track);
      invalidate();
      return ()=>{
        if(active.current.get(job.ref)!==track)return;
        active.current.delete(job.ref);
        reset(track);
        if(active.current.size===0)delete canvas.dataset.physicalDrop;
        invalidate();
      };
    });
    return ()=>{
      end();
      for(const track of active.current.values())reset(track);
      active.current.clear();
      delete canvas.dataset.physicalDrop;
    };
  },[canvas,owner,invalidate]);
  useFrame(state=>{
    if(!active.current.size)return;
    const now=owner.performance.now();
    const bounds=canvas.getBoundingClientRect();
    for(const [ref,track] of active.current) {
      const {job}=track;
      const row=layout.cards.find((r:CardPlacement)=>!r.zone&&!r.relation&&r.card?.id===ref&&!r.card.faceDown);
      const node=nodes.get(ref),key=sceneArtworkKey(row?.card),lease=key?textures.get(key):undefined;
      if(!row||!node||!lease?.texture){
        if(!track.began&&(now-track.start>490||lease?.failed)){
          active.current.delete(ref);
          job.fallback();
        }else if(track.began){
          active.current.delete(ref);reset(track);job.present(job.contact+job.rebound,job.finish,true);
        }else invalidate();
        continue;
      }
      if(track.node && track.node!==node)reset(track);
      track.node=node;
      if(node.parent)node.parent.visible=true;
      // A slow frame must not stretch a short drop across the next turn.
      // Still paint the contact pose once before advancing into rebound.
      if (track.last !== undefined) {
        const elapsed = Math.min(120, Math.max(0, now - track.last));
        track.time = Math.min(track.hit ? job.contact + job.rebound : job.contact, track.time + elapsed);
      }
      track.last=now;
      track.began=true;
      const t=clamp(track.time/job.contact),tip=1-ease(clamp(t/.885));
      const post=clamp((track.time-job.contact)/job.rebound);
      const e=placementFace(row);
      const base=screenToWorld(rectCenter(row),size,e);
      // Exact inverse projection at the height of the airborne face.
      const length=row.height/Math.cos(pitch),src=job.start;
      const sx=src.x+src.width/2-bounds.left,sy=src.y+src.height/2-bounds.top;
      const h=Math.min(size.height*.19,Math.max(src.height*.35,length*.56));
      const start=screenToWorld(perspective?unprojectPoint({x:sx,y:sy},size,h):{x:sx,y:sy},size,h);
      const perspectiveScale=perspective?1-(h*Math.cos(pitch)+start[2]*Math.sin(pitch))/perspectiveDistance(size.height):1;
      // Undo the resting slab's face turn at launch. Battles rotate the
      // other way from tapped permanents, then settle in landscape.
      const turn=row.card?.landscape?Math.PI*.5:row.card?.tapped?-Math.PI*.5:0;
      const w=perspectiveScale*(turn?src.height:src.width)/(row.width-3);
      const d=perspectiveScale*(turn?src.width:src.height)/(length-3);
      const move=ease(clamp(t/.753)),from=1-move;
      const side=Math.sign(start[0]-base[0])||1;
      // Extend the approach for tall drops so the last painted interval
      // covers less distance before the first frame of the spreading light.
      const fall=job.commander?clamp((t-.62)/.38):job.land?clamp((t-.70)/.30):clamp((t-.65)/.35);
      const height=(job.commander?1.42:job.land?.48:.64)*length;
      const float=Math.sin(move*Math.PI),drop=job.land?fall*fall:fall*fall*(1.55-.55*fall);
      const brace=job.commander?.33*move*(1-drop):0;
      const rebound=post<1?Math.sin(Math.PI*post)*Math.exp(-post*2.7):0;
      const rise=(h-e)*from+height*move*(1-drop)+length*(float*.23+rebound*.14);
      // The last approach is vertical. Every transform is the identity at
      // first contact, including for a tapped card with a rotated face.
      node.position.set((start[0]-base[0])*from,rise,(start[2]-base[2])*from);
      node.rotation.set(pitch*tip-.18*float+.05*rebound,turn*tip+side*.17*float,
        side*(.114*float-.026*rebound),"ZXY");
      // The fan angle is clockwise on screen. Apply it about the
      // camera axis after undoing the slab's resting face turn.
      if (job.angle && t < .35) node.rotateOnWorldAxis(corner.current.setFromMatrixColumn(camera.matrixWorld, 2),
        -job.angle * Math.PI / 180 * (1 - ease(t / .35)));
      node.scale.set(1+(w-1)*from+.13*float+brace,1,1+(d-1)*from+.13*float+brace);
      if (!track.hit && t < 1) {
        clearTop(node, camera, corner.current, row.width, length, e, bounds.height, t, rise);
        track.mask ??= captionMask(canvas);
        track.mask.project(node, camera, bounds, row.width, length, e);
      }
      if(canvas.dataset.physicalDrop!==ref)canvas.dataset.physicalDrop=ref;
      if(t===1&&!track.hit) {
        track.hit=true;
        reset(track);
        node.updateWorldMatrix(true,true);
        // The contact datum is the resting print plane. Descendant groups
        // carry transient hover, flight and rebound offsets, not slab depth.
        const point=new Vector3(0,e,0).applyMatrix4(node.matrixWorld).project(camera);
        const x=(point.x+1)*bounds.width/2+bounds.x,y=(1-point.y)*bounds.height/2+bounds.y;
        const contact=new DOMRect(x-job.finish.width/2,y-job.finish.height/2,job.finish.width,job.finish.height);
        // CSS coordinates of the projected top plane. Its center, long
        // edges and four corners all follow the slab's perspective; the
        // contact footprint isn't the bounding rectangle of a trapezoid.
        const matrix=new Matrix4().set(
          row.width/job.finish.width,0,0,-row.width/2,
          0,0,1,e,
          0,length/job.finish.height,0,-length/2,
          0,0,0,1,
        ).premultiply(node.matrixWorld).premultiply(camera.matrixWorldInverse).premultiply(camera.projectionMatrix);
        const m=matrix.elements,depth=m[3]*job.finish.width/2+m[7]*job.finish.height/2+m[15];
        for(let k=0;k<16;k+=4){
          m[k]=bounds.width*.5*(m[k]+m[k+3])/depth;
          m[k+1]=bounds.height*.5*(-m[k+1]+m[k+3])/depth;
          m[k+2]=k===8?1:0;
          m[k+3]/=depth;
        }
        job.present(job.contact,contact,true,"matrix3d("+m.join(",")+")");
      }else if(t===1&&post>=1) {
        reset(track);
        active.current.delete(ref);
        if(!active.current.size)delete canvas.dataset.physicalDrop;
        job.present(job.contact+job.rebound,job.finish,true);
      }else if(!track.hit)job.present(0,job.finish,true);
      invalidate();
    }
    if(!active.current.size)refreshHover(state);
  }, -2); // Contact precedes both arrival shader passes on this paint.
  return active;
}
