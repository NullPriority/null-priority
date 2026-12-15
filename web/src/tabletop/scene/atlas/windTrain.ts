import {DynamicDrawUsage,type BufferAttribute,type BufferGeometry} from "three";
import type {BankLight} from "./bankLight";

export type Pivot = {first:number;end:number;x:number;z:number;ratio:number;continuous?:boolean;surge?:number};

// The motion comes from the same clock that illuminates the edge. Keep
// rotation local to the machined part so its axle never drifts. Both the
// shadow pass and the camera see the same geometry.
export function windTrain(geometry:BufferGeometry,pivots:Pivot[],drive:BankLight) {
  const position=geometry.getAttribute("position") as BufferAttribute;
  const normal=geometry.getAttribute("normal") as BufferAttribute;
  const rest=position.array.slice(),axes=normal.array.slice();
  position.setUsage(DynamicDrawUsage);
  normal.setUsage(DynamicDrawUsage);
  const smooth=pivots.some(p=>p.continuous || p.surge!==undefined);
  let previous=0,teeth=0,drawn=0;
  return ()=>{
    const phase=drive.uRimPhase.value;
    if(phase===previous)return;
    teeth=phase<previous?0:teeth+(phase-previous)*(1.28+drive.uWorldEnergy.value*2.46);
    previous=phase;
    const k=Math.floor(teeth);
    const step=k+.5-.5*Math.cos(Math.min(1,(teeth-k)*2.8)*Math.PI);
    if(!smooth&&step===drawn)return;
    drawn=step;
    position.clearUpdateRanges();
    normal.clearUpdateRanges();
    for(const {first,end,x,z,ratio,continuous,surge} of pivots){
      // Phase lag keeps adjacent reeds out of lockstep. A still frame
      // always restores their exact original sculpt, including normals.
      const turn=surge===undefined ? (continuous?teeth:step) :
        Math.sin(phase*1.43+surge)-Math.sin(surge)+drive.uWorldEnergy.value*.66;
      const a=ratio*turn,c=Math.cos(a),s=Math.sin(a);
      for(let i=first;i<end;i++){
        const j=i*3,u=rest[j]-x,v=rest[j+2]-z;
        position.setXYZ(i,x+u*c-v*s,rest[j+1],z+u*s+v*c);
        normal.setXYZ(i,c*axes[j]-s*axes[j+2],axes[j+1],s*axes[j]+c*axes[j+2]);
      }
      position.addUpdateRange(first*3,(end-first)*3);
      normal.addUpdateRange(first*3,(end-first)*3);
    }
    position.needsUpdate=normal.needsUpdate=true;
  };
}
