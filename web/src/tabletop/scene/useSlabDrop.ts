import { useFrame,useThree } from "@react-three/fiber";
import { useLayoutEffect,useRef } from "react";
import { Matrix4, Vector3, type Group } from "three";
import { captionMask } from "./captionMask";
import { registerInbound, type Inbound } from "../motion/inbound";
import { type BoardLayout, type Size, type CardPlacement, pitch, perspectiveDistance, screenToWorld,
  unprojectPoint, placementFace, rectCenter, sceneArtworkKey } from "./boardLayout";

const ease=(t:number)=>t*t*(3-2*t);
const clamp=(t:number)=>Math.max(0,Math.min(t,1));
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

// A drop changes the matrix of the same mesh that rests on the table. Only
// the original print stays at its source while a texture is being decoded.
export function useSlabDrop(layout:BoardLayout,size:Size,perspective:boolean,nodes:Map<string,Group>,
  textures:ReadonlyMap<string,Lease>){
  const canvas=useThree(s=>s.gl.domElement),invalidate=useThree(s=>s.invalidate);
  const camera=useThree(s=>s.camera);
  const active=useRef(new Map<string,Track>());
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
  useFrame(()=>{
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
      if(track.last!==undefined)track.time+=Math.max(0,Math.min(37,now-track.last));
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
      const tapped=Boolean(row.card?.tapped);
      const w=perspectiveScale*(tapped?src.height:src.width)/(row.width-3);
      const d=perspectiveScale*(tapped?src.width:src.height)/(length-3);
      const move=ease(clamp(t/.753)),from=1-move;
      const side=Math.sign(start[0]-base[0])||1;
      const fall=job.commander?clamp((t-.74)/.26):clamp((t-.70)/.30);
      const height=(job.commander?1.42:job.land?.48:.64)*length;
      const float=Math.sin(move*Math.PI),drop=job.commander?fall**3:fall*fall;
      const brace=job.commander?.33*move*(1-drop):0;
      const rebound=post<1?Math.sin(Math.PI*post)*Math.exp(-post*2.7):0;
      const rise=(h-e)*from+height*move*(1-drop)+length*(float*.23+rebound*.14);
      // The last approach is vertical. Every transform is the identity at
      // first contact, including for a tapped card with a rotated face.
      node.position.set((start[0]-base[0])*from,rise,(start[2]-base[2])*from);
      node.rotation.set(pitch*tip-.18*float+.05*rebound,(tapped?-Math.PI*.5:0)*tip+side*.17*float,
        side*(.114*float-.026*rebound),"ZXY");
      node.scale.set(1+(w-1)*from+.13*float+brace,1,1+(d-1)*from+.13*float+brace);
      if (!track.hit && t < 1) {
        track.mask ??= captionMask(canvas);
        track.mask.project(node, camera, bounds, row.width, length, e);
      }
      if(canvas.dataset.physicalDrop!==ref)canvas.dataset.physicalDrop=ref;
      if(t===1&&!track.hit) {
        track.hit=true;
        reset(track);
        node.updateWorldMatrix(true,true);
        const point=new Vector3(0,node.children.at(-1)?.children.at(-1)?.position.y??e,0).applyMatrix4(node.matrixWorld).project(camera);
        const x=(point.x+1)*bounds.width/2+bounds.x,y=(1-point.y)*bounds.height/2+bounds.y;
        const contact=new DOMRect(x-job.finish.width/2,y-job.finish.height/2,job.finish.width,job.finish.height);
        // CSS coordinates of the projected top plane. Its center, long
        // edges and four corners all follow the slab's perspective; the
        // contact footprint isn't the bounding rectangle of a trapezoid.
        const surfaceY=node.children.at(-1)?.children.at(-1)?.position.y??e;
        const matrix=new Matrix4().set(
          row.width/job.finish.width,0,0,-row.width/2,
          0,0,1,surfaceY,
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
  });
  return active;
}
