import type { BufferGeometry } from "three";

// Weight by projected surface area instead of vertex count. A finely
// tessellated curl shouldn't win over a much larger fan of leaves.
export function impactField(geometry: BufferGeometry | undefined, aspect: number, left: number, right: number) {
  const bins = Array.from({length:8},()=>({ x:0,z:0,r:0,g:0,b:0,w:0 }));
  const points=geometry?.getAttribute("position"), pigment=geometry?.getAttribute("pigment");
  let west=0,east=0;
  if (points && pigment) for(let i=0;i<points.count;i+=3){
    const x=points.getX(i),y=points.getY(i),z=points.getZ(i);
    const a=points.getX(i+1)-x,b=points.getY(i+1)-y,c=points.getZ(i+1)-z;
    const d=points.getX(i+2)-x,e=points.getY(i+2)-y,f=points.getZ(i+2)-z;
    const weight=Math.hypot(b*f-c*e,c*d-a*f,a*e-b*d);
    const px=x+(a+d)/3,pz=(z+(c+f)/3)/aspect;
    if (px<-.43) west+=weight*(-px);
    else if(px>.43)east+=weight*px;
    const bin=bins[(8+Math.round(Math.atan2(pz,px)*4/Math.PI))%8];
    bin.x+=px*weight;bin.z+=pz*weight;
    bin.r+=pigment.getX(i)*weight;bin.g+=pigment.getY(i)*weight;bin.b+=pigment.getZ(i)*weight;
    bin.w+=weight;
  }
  const mirror=(west>east && left<right || east>west && left>right)?-1:1;
  const max=Math.max(.001,...bins.map(a=>a.w));
  const lobes=[], tones=[];
  for(const bin of bins){
    const w=Math.max(.000001,bin.w);
    const x=bin.x/w*mirror,z=bin.z/w;
    const room=x<0?left:right;
    const energy=Math.sqrt(bin.w/max);
    const distance=Math.max(.01,Math.max(Math.abs(x),Math.abs(z)));
    // A floor rotated about X maps positive V toward negative Z.
    lobes.push(x/distance*.5,-z/distance*.5,.15+.24*energy,energy*(.32+.68*room));
    const scale=1/Math.max(.16*w,bin.r,bin.g,bin.b);
    tones.push(bin.r*scale,bin.g*scale,bin.b*scale);
  }
  return { mirror, lobes, tones };
}
