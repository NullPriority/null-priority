import { CatmullRomCurve3, Mesh, PlaneGeometry, Vector3, type Scene } from "three";
import { screenToWorld, unprojectPoint, type Size, type Rect } from "../boardLayout";
import { clearOf } from "./visitPath";
import { clampRange } from "./motionMath.ts";

type Ground=(x:number,z:number)=>number;
type Sample={x:number;z:number;y:number;yaw:number};
export type FoxTrail = {
  unit:number; into:number; out:number;
  at:(distance:number,side?:number)=>Sample;
};

const clamp=(x:number,hi:number)=>clampRange(x,0,hi);

// PlaneGeometry splits each grid square on the top-right to bottom-left
// diagonal. Read the triangle under each pad, including the sculpted bank.
export function foxGround(scene:Scene):Ground {
  let ground:Ground=()=>0;
  scene.traverse(obj=>{
    if(!(obj instanceof Mesh)||!obj.receiveShadow||!(obj.geometry instanceof PlaneGeometry)||
        Math.abs(obj.rotation.x+Math.PI/2)>.001||obj.position.y!==-.48)return;
    const {width,height,widthSegments:n,heightSegments:m}=obj.geometry.parameters;
    const attr=obj.geometry.attributes.position;
    ground=(x,z)=>{
      const u=clamp(((x-obj.position.x)/width+.5)*n,n);
      const v=clamp(((z-obj.position.z)/height+.5)*m,m);
      const i=Math.min(n-1,Math.floor(u)),j=Math.min(m-1,Math.floor(v));
      const k=i+j*(n+1),dx=u-i,dz=v-j;
      const b=attr.getZ(k+1),c=attr.getZ(k+n+1);
      return obj.position.y+(dx+dz<1?
        attr.getZ(k)*(1-dx-dz)+b*dx+c*dz:
        attr.getZ(k+n+2)*(dx+dz-1)+b*(1-dz)+c*(1-dx));
    };
  });
  return ground;
}

// Reserve an open crescent of the right border at map load. Use the same
// world spline through later turn changes, targeting, casts and responses.
export function foxTrail(size:Size,perspective:boolean,boxes:Rect[],ground:Ground):FoxTrail|undefined{
  const {width:w,height:h}=size;
  if(w<600||h<360)return;
  for(const [depth,top,span,factor] of [
    [.084,.133,.29,1.44],[.064,.119,.26,1.28],[.051,.093,.224,1.13],
    [.041,.113,.207,.97],[.037,.211,.193,.91],[.031,.173,.224,.88],
    [.027,.213,.189,.83],[.024,.141,.21,.74],
  ]){
    const unit=Math.min(w/1600,h/1000)*factor;
    const nodes=[
      [-.039,0],[.26*depth,.06],[.82*depth,.235],[depth,.465],
      [.872*depth,.705],[.39*depth,.914],[-.081,1],
    ].map(([inset,t])=>({x:w*(1-inset),y:h*(top+span*t)}));
    if(nodes.some(p=>!clearOf({x:p.x,y:p.y-unit*14},boxes,unit*30)))continue;
    const curve=new CatmullRomCurve3(nodes.map(p=>
      new Vector3(...screenToWorld(perspective?unprojectPoint(p,size,0):p,size,0)).divideScalar(unit)));
    const total=curve.getLength();
    const steps=Math.ceil(total);
    const pts=curve.getSpacedPoints(steps);
    // Stop just before the apex so the chest faces the player and the
    // muzzle can turn to the cards while all four feet remain planted.
    const into=total*.385;
    const trail:FoxTrail={
      unit,into,out:total-into,
      at(d,side=0){
        const f=(d+into)*steps/total;
        const i=clamp(Math.floor(f),steps-1);
        const a=pts[i],b=pts[i+1];
        const yaw=Math.atan2(b.x-a.x,b.z-a.z);
        const x=a.x+(b.x-a.x)*(f-i)+Math.cos(yaw)*side;
        const z=a.z+(b.z-a.z)*(f-i)-Math.sin(yaw)*side;
        return {x,z,yaw,y:ground(x*unit,z*unit)/unit};
      },
    };
    return trail;
  }
}

export function patrol(trail:FoxTrail,time:number){
  const speed=37.5;
  const slow=.62;
  const arrive=trail.into/speed+slow*.5,depart=arrive+11.7;
  const vanish=depart+trail.out/speed+slow*.5;
  const t=time%(vanish+7.4);
  function arc(x:number){
    if(x<=0)return 0;
    return speed*(x<slow?x*x/(2*slow):x-slow*.5);
  }
  return {d:arc(t-depart)-arc(arrive-t),state:t<arrive?"enter":t<depart?"look":t<vanish?"leave":"away",sleep:vanish+7.4-t};
}
