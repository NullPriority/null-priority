import { BufferGeometry, Float32BufferAttribute } from "three";
import { recipes } from "./recipes.ts";

const tau = Math.PI * 2;
export const angularSamples = 240;
export const radialSteps = 28;
const count = angularSamples;
const rows = radialSteps;

// Project the hand-shaped gestures into a continuous pressure field. Their
// footprints, height, handedness and timing drive the water, dust and heat.
// The construction geometry never appears as a freestanding object.
export function surfaceWave(gesture: BufferGeometry, key: string, aspect: number, seed: number) {
  const pos=gesture.getAttribute("position"), born=gesture.getAttribute("clock");
  const field=new Float32Array(count), level=new Float32Array(count), starts=new Float32Array(count);
  const recipe=recipes[key], curls=recipe[7];
  for(let i=0;i<pos.count;i+=3){
    const x=pos.getX(i),z=pos.getZ(i),h=pos.getY(i);
    const ax=pos.getX(i+1)-x, az=pos.getZ(i+1)-z, ah=pos.getY(i+1)-h;
    const bx=pos.getX(i+2)-x, bz=pos.getZ(i+2)-z, bh=pos.getY(i+2)-h;
    const area=Math.hypot(az*bh-ah*bz,ah*bx-ax*bh,ax*bz-az*bx);
    const angle=Math.atan2((z+(az+bz)/3)/aspect,x+(ax+bx)/3)*count/tau;
    const width=(2.8+Math.min(5,area*160)+Math.max(0,h)*5)*(count/176);
    const height=Math.max(h,pos.getY(i+1),pos.getY(i+2));
    for(let k=Math.floor(angle-width*2);k<=angle+width*2;k++){
      const j=(k+count)%count;
      const influence=Math.exp(-(((k-angle)/width)**2))*Math.sqrt(area);
      field[j]+=influence;
      level[j]+=influence*height;
      starts[j]+=influence*born.getX(i);
    }
  }
  const max=Math.max(.00001,...field);
  // A triangle can finish exactly between angular bins. Use a compact
  // periodic filter so its contribution cannot form a hard radial seam.
  const blend = (values: Float32Array, i: number) => {
    const at = (k: number) => values[(i+k+count)%count];
    return (at(-3)+3*at(-2)+6*at(-1)+8*at(0)+6*at(1)+3*at(2)+at(3))/28;
  };
  const positions=[], params=[], indices=[];
  // Flow leaves the print along a changing, non-circular cross section.
  // Duplicate the seam only for interpolation of the unwrapped angle.
  for(let i=0;i<=count;i++){
    const j=i%count, angle=i*tau/count;
    const x=Math.cos(angle), z=Math.sin(angle);
    const r=.5/Math.max(Math.abs(x),Math.abs(z));
    const drift=seed*2.8;
    const low=Math.sin(angle*3+drift)*.46+Math.cos(angle*2+seed*13)*.31;
    const fine=Math.sin(curls*angle+drift)*.24+.12*Math.sin(13*angle+drift);
    const weight = blend(field,j);
    const plume=Math.sqrt(weight/max);
    const impulse=Math.min(1.12,Math.max(.06,.22+plume*.77+low*.31+fine*.31));
    const delay=blend(starts,j)/(weight+.004*max);
    const lift=blend(level,j)/(weight+.004*max);
    for(let row=0;row<=rows;row++){
      const u=row/rows;
      // Each vertex starts just behind the contact edge. The height field
      // keeps the tallest portions close to the curved leading crest.
      positions.push(x*r, u, z*r*aspect);
      params.push(angle, impulse, lift, delay);
      if(i && row) {
        const a=i*(rows+1)+row, b=a-rows-1;
        indices.push(b-1,b,a, b-1,a,a-1);
      }
    }
  }
  const geo=new BufferGeometry();
  geo.setIndex(indices);
  geo.setAttribute("position",new Float32BufferAttribute(positions,3));
  geo.setAttribute("pulse",new Float32BufferAttribute(params,4));
  return geo;
}
