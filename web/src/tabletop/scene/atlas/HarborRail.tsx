import {useLayoutEffect, useMemo} from "react";
import {Group, InstancedMesh, Mesh, Object3D, type MeshStandardMaterial} from "three";
import {screenToWorld, unprojectPoint, type BoardLayout, type Size} from "../boardLayout";
import {Sculpt, metal, type V, type Paint} from "../characters/sculpt";
import {agedBronze} from "./sanctuary";
import {livingPlacement} from "./livingPlacement";
import {obstructions} from "./visitPath";

const iron=metal("#24272e"), brass=metal("#ad703b"), warm=metal("#e4ad64");
const oak:Paint=["#633625",.64,.04], sapwood:Paint=["#865036",.59,.06];
const cord:Paint=["#ad8857",.89,.02], bronze=metal("#42716d");
const horizontal:V=[Math.PI/2,0,0];
const skip=()=>undefined;
type RailProps={size:Size; layout:BoardLayout; perspective:boolean};
const bayLength=123;

// Shape one stanchion and two spans in dock coordinates. A swept handrail
// joins solid bays; a catenary and belaying pins mark the open moorings.
function stanchion(m:Sculpt) {
  m.loft(iron,[[-22,12,15],[1,14,16],[5,13,14],[7,9,9],[7,.1,.1]],undefined,undefined,8,1);
  m.loft(oak,[[5,9,9],[10,8,8],[19,6,6],[31,7,7],[33,8,8]],undefined,
    (u,v)=>.73+.15*Math.sin(50*u+v),8,1);
  m.loft(brass,[[27,8,8],[32,9,9],[35,8,8],[36,.1,.1]],undefined,undefined,10,1);
  m.loft(bronze,[[35,7,7],[38,6,6],[41,3,3],[41,.2,.2]],undefined,undefined,8,1);
  for(const [h,r] of [[4,13],[10,8],[26,7],[34,9]])m.bezel(h>30?warm:brass,[0,h,0],r,r,1.08,horizontal,12);
  m.oval(warm,[0,41,0],[2.8,2.5,2.8],[0,0,0],8,5);
  m.line(brass,[[-12,19,0],[0,18,0],[12,19,0]],2.3,1,7,1);
  for(const x of [-12,12])m.oval(warm,[x,19,0],[2.6,2.6,2.6],[0,0,0],7,4);
  for(let j=0;j<3;j++)m.bezel(cord,[0,13+1.86*j,0],7.9,7.9,.93,[1.56,.04*j,-.086],12);
}
function beam(m:Sculpt) {
  // One bevelled run of solid hardwood with a narrow burnished lip.
  const a=bayLength/2;
  m.sweep(oak,[[0,23,-a,6,8],[0,21,-a*.53,7,9],[0,20,0,7,9],[0,21,a*.53,7,9],[0,23,a,6,8]],
    1,12,[1,0,0],3);
  m.sweep(sapwood,[[0,29,-a,7,3],[0,26,0,7,3],[0,29,a,7,3]],1,12,[1,0,0],4);
  m.line(brass,[[0,32,-a],[0,30,-a*.54],[0,29,0],[0,30,a*.54],[0,32,a]],1.1,1,6,2);
  for(const side of [-1,1]){
    m.sweep(iron,[[0,5,side*(a-3),5],[0,7,side*(a-15),4],[0,15,side*(a-27),2]],1,8,[1,0,0],3);
    const z=side*(a-21);
    m.bezel(brass,[0,22,z],7.6,9.3,1.48,[0,0,0],14);
    m.oval(warm,[0,31.7,z],[1.7,1.2,1.7],[0,0,0],7,4);
  }
}
function hawser(m:Sculpt) {
  const points:V[]=[], braid:V[]=[];
  for(let j=0;j<=24;j++){
    const u=j/12-1, y=8+9*u*u, z=u*bayLength/2;
    points.push([.8,y,z]);
    braid.push([.8+1.22*Math.sin(j*2.55),y+1.27*Math.cos(j*2.55),z]);
  }
  // The tangent at the low point runs along Z. Use the transverse axis
  // as the sweep reference so the centre of the rope keeps its diameter.
  m.sweep("#775536",points.map(p=>[...p,2.1]),1,7,[1,0,0],1);
  m.sweep(cord,braid.map(p=>[...p,.84]),1,5,[1,0,0],1);
}
function assemble(material:MeshStandardMaterial, make:(m:Sculpt)=>void) {
  const model=new Sculpt(new Group(),material,"table");
  make(model);
  const mesh=new InstancedMesh((model.close().children[0] as Mesh).geometry,material,36);
  mesh.count=0;
  mesh.frustumCulled=false;
  mesh.raycast=skip;
  mesh.castShadow=mesh.receiveShadow=true;
  return mesh;
}

export function HarborRail({size,layout,perspective}:RailProps){
  const rig=useMemo(()=>{
    const paint=agedBronze("voyage");
    const posts=assemble(paint,stanchion), caps=assemble(paint,beam), lines=assemble(paint,hawser);
    return {paint,posts,caps,lines,meshes:[posts,caps,lines]};
  },[]);
  useLayoutEffect(()=>()=> {
    for(const item of rig.meshes){item.geometry.dispose();item.dispose();}
    rig.paint.dispose();
  },[rig]);
  useLayoutEffect(()=>{
    const {height,width}=size;
    const unit=Math.min(height/1000,width/1600);
    const obstacles=obstructions(layout,size,perspective);
    const bank=livingPlacement(layout,size,perspective);
    if(bank)obstacles.push({x:bank.x-bank.unit*54,y:bank.y-bank.extent,
      width:bank.unit*108,height:bank.extent*2});
    const basis=new Object3D();
    const bays=Math.min(15,Math.max(8,Math.round(height/(unit*119))));
    for(const item of rig.meshes)item.count=0;
    for(const side of [-1,1]){
      const point=(i:number)=>{
        const y=(i-.22)*height/(bays-1);
        let edge=unit*(34+5*Math.cos(i*.85+side)+3.7*Math.sin(i*1.64));
        // Lower the rail out of the picture beside a filled well. The cap
        // must never break through the corner of a playable card.
        const radius=height/(bays-1)*.78+25*unit;
        for(const box of obstacles) if(y>box.y-radius && y<box.y+box.height+radius) {
          const gap=side<0?box.x:width-box.x-box.width;
          edge=Math.min(edge,gap-17*unit);
        }
        const p={x:side<0?edge:width-edge,y};
        return screenToWorld(perspective?unprojectPoint(p,size,0):p,size,0);
      };
      let from=point(0);
      for(let i=1;i<=bays;i++){
        const to=point(i), x=to[0]-from[0], z=to[2]-from[2];
        basis.rotation.set(0,Math.atan2(x,z),0);
        basis.scale.set(unit,unit,Math.hypot(x,z)/bayLength);
        basis.position.set((from[0]+to[0])/2,0,(from[2]+to[2])/2);
        basis.updateMatrix();
        const open=(i+(side>0?1:0))%4===0 || (i===1 && side>0);
        const span=open?rig.lines:rig.caps;
        span.setMatrixAt(span.count++,basis.matrix);
        basis.position.set(...to);
        basis.scale.setScalar(unit);
        basis.updateMatrix();
        rig.posts.setMatrixAt(rig.posts.count++,basis.matrix);
        from=to;
      }
    }
    for(const item of rig.meshes)item.instanceMatrix.needsUpdate=true;
  },[rig,layout,perspective,size]);
  return <group name="Harbor gunwales" dispose={null}>
    {rig.meshes.map((mesh,i)=><primitive object={mesh} key={i}/>)}
  </group>;
}
