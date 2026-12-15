import { useMemo } from "react";
import { useFrame, useThree } from "@react-three/fiber";
import { Mesh, Vector3 } from "three";

export function FaceClearance() {
  const camera=useThree(state=>state.camera);
  const scene=useThree(state=>state.scene);
  const viewport=useThree(state=>state.size);
  const canvas=useThree(state=>state.gl.domElement);
  const temp=useMemo(()=>new Vector3(),[]);
  const sampled=useMemo(()=>new WeakMap<object,number[]>(),[]);
  useFrame(()=>{
    if (!(window as any).keeperProof) return;
    const sigil=scene.getObjectByName("keeper-sigil") as Mesh | undefined;
    const opening=scene.getObjectByName("keeper-opening") as Mesh | undefined;
    if(!sigil || !opening) return;
    sigil.updateWorldMatrix(true,false);
    opening.updateWorldMatrix(true,false);
    camera.updateWorldMatrix(true,false);
    function xy(node:Mesh,index:number) {
      temp.fromBufferAttribute(node.geometry.getAttribute("position"),index).applyMatrix4(node.matrixWorld).project(camera);
      return {x:temp.x*viewport.width*.5,y:temp.y*viewport.height*.5};
    }
    const border = Array.from({length:140},(_,i)=>xy(opening,i));
    let closest=Infinity;
    let outside=false;
    const positions=sigil.geometry.getAttribute("position");
    // Support points of the three extruded strokes account for widths
    // and bevels, even when the mark tilts in a bow.
    let vertices=sampled.get(positions);
    if (!vertices) {
      const far=Array.from({length:192},()=>({distance:-Infinity,index:0}));
      for (let i=0;i<positions.count;i++){
        const x=positions.getX(i),y=positions.getY(i);
        const bucket=(positions.getZ(i)>0?96:0)+Math.floor((Math.atan2(y,x)+Math.PI)*96/(2*Math.PI)) % 96;
        const distance=x*x+y*y;
        if (distance>far[bucket].distance) far[bucket]={distance,index:i};
      }
      vertices=far.filter(point=>point.distance>=0).map(point=>point.index);
      sampled.set(positions,vertices);
    }
    for(const index of vertices) {
      const p=xy(sigil,index);
      let within=false;
      for(let k=0;k<border.length;k++){
        const a=border[k], b=border[(k+1)%border.length];
        if((a.y>p.y)!==(b.y>p.y) && p.x<((b.x-a.x)*(p.y-a.y)/(b.y-a.y)+a.x)) within=!within;
        const dx=b.x-a.x,dy=b.y-a.y;
        const t=Math.max(0,Math.min(1,((p.x-a.x)*dx+(p.y-a.y)*dy)/(dx*dx+dy*dy || 1)));
        closest=Math.min(closest,Math.hypot(p.x-a.x-t*dx,p.y-a.y-t*dy));
      }
      if(!within) outside=true;
    }
    (window as any).lastRim={outside,closest};
    const store=(window as any).keeperProof;
    const key=canvas.closest(".figure-studio")?"studio":"table";
    const sample=store[key] ?? {min:Infinity,frames:0,intersections:0};
    sample.frames++;
    if(outside) sample.intersections++;
    sample.min=Math.min(sample.min,closest);
    store[key]=sample;
  });
  return null;
}
