import {useEffect, useMemo} from "react";
import {useGroveBreeze} from "../useIdleVisit";
import {BufferGeometry, Color, DoubleSide, Float32BufferAttribute, type Material} from "three";
import {limit} from "./gutter";

const {sin, cos, PI, pow}=Math;

// Everything is rooted in the same coordinates as the carved shelf. Across
// each blade the two flanks meet at a raised vein. Travel down the stem is
// independent of travel along the leaflet, so the tip follows the stem.
export function understory(pitched:boolean, small:boolean, ground:BufferGeometry, width:number, depth:number) {
  let seed=20143;
  const rnd=()=>((seed=Math.imul(seed,1664525)+1013904223|0)>>>0)/4294967296;
  const positions:number[]=[], colors:number[]=[], flex:number[]=[], indices:number[]=[];
  const green=["#64874b","#5a7741","#82a753","#357357","#65884f","#719458","#4b7842"].map(s=>new Color(s));
  const earth=new Color("#2f4424"), midrib=new Color("#a6a55b");
  function blade(x:number,z:number,y:number,angle:number,length:number,width:number,rise:number,
    tint:Color,offset:number,reach:number,phase:number,steps:number,arch:number,twist:number,stem=false) {
    const base=positions.length/3;
    const c=cos(angle),s=sin(angle);
    for(let j=0;j<=steps;j++){
      const u=j/steps;
      const taper=stem ? 1-.86*u : .017+pow(sin(PI*pow(u,.82)),.72);
      const bow=arch*u*(1-u)*4;
      const drift=twist*length*u*u;
      for(const side of [-1,0,1]){
        const w=width*side*taper, lane=drift+w;
        const h=y+rise*u+bow+(1-Math.abs(side))*width*.38*taper+w*twist;
        positions.push(x+c*u*length-s*lane,Math.min(-1.2,h),z+s*u*length+c*lane);
        const v=(.32+.59*u+.12*(1-Math.abs(side))+.06*side)*(.87+offset*.012);
        colors.push(tint.r*v,tint.g*v,tint.b*v);
        flex.push(offset+reach*u*u,phase,u,side);
      }
      if(!j)continue;
      const i=base+j*3;
      indices.push(i-3,i,i-2,i-2,i,i+1,i-2,i+1,i-1,i-1,i+1,i+2);
    }
  }
  for(const bank of [-1,1]){
    for(let patch=0;patch<(small?6:12);patch++){
      const z0=-505+((patch+.2+rnd()*.57)/(small?6:12))*1010;
      const at=limit(z0,pitched)-26-rnd()*40;
      // Fern crowns and curled blades run along the hollows between lamps.
      const length=(small?60:103)+rnd()*45;
      for(let f=0;f<(small?2:3);f++){
        const x=bank*(at+rnd()*14), z=z0+rnd()*15;
        const a=(bank===1?PI:0)+(f-1)*(.74+rnd()*.47)+.5*(rnd()-.5);
        const len=length*(f===1?1:.57+rnd()*.3);
        const c=cos(a),s=sin(a), bend=(rnd()-.5)*.55, hue=green[(rnd()*green.length)|0];
        const phase=rnd()*6.28, amp=13+13*rnd(), count=small?6:10;
        blade(x,z,-29,a,len,1.32,24,midrib,0,amp,phase,12,7,bend,true);
        for(let i=1;i<=count;i++){
          const u=i/(count+1);
          const midX=x+len*(c*u-s*bend*u*u),midZ=z+len*(s*u+c*bend*u*u);
          const elevation=-29+24*u+28*u*(1-u);
          for(const dir of [-1,1]){
            const l=len*(.04+.195*pow(sin(PI*u),.62))*(1.04-.33*u)*(.81+.28*rnd());
            const direction=a+Math.atan(2*u*bend)+dir*(1.32-.78*u);
            blade(midX,midZ,elevation,direction,l,l*.156,1.2+2*rnd(),hue,
              amp*u*u,2.5,phase,4,1.4,dir*(.1+rnd()*.14));
          }
        }
      }
      // The shortest growth is clustered instead of covering the play area.
      for(let k=0;k<(small?6:18);k++){
        const z=z0+(rnd()-.5)*86, d=52+86*rnd();
        const x=bank*(limit(z,pitched)-d);
        const y=-5-17*Math.max(0,1-(d-52)/65);
        const hue=rnd()<.14?earth:green[(rnd()*green.length)|0];
        const phase=rnd()*6.28;
        for(let i=0;i<5;i++){
          const a=i*1.26+phase;
          blade(x+1.8*cos(a),z+1.8*sin(a),y,a,4+rnd()*11,.68+rnd()*1.35,
            5+rnd()*9,hue,0,4+4*rnd(),phase,3,2,.07);
        }
      }
    }
  }
  // Sample the real triangles of the shale. This keeps the moss feet
  // attached on inclines without raising a second surface above a card.
  const faces=ground.getIndex(), bed=ground.getAttribute("position");
  if (!small && faces && width>0 && depth>0) {
    const grass=[new Color("#516934"),new Color("#557e3f"),new Color("#72964c"),new Color("#395d39")];
    for (let i=0;i<3800;i++) {
      const k=Math.floor(rnd()*faces.count/3)*3;
      const a=faces.getX(k), b=faces.getX(k+1), c=faces.getX(k+2);
      const u=Math.sqrt(rnd()), v=rnd();
      const mix=(p:number,q:number,r:number)=>(1-u)*p+u*((1-v)*q+v*r);
      const x=mix(bed.getX(a),bed.getX(b),bed.getX(c))*1600/width;
      const z=-mix(bed.getY(a),bed.getY(b),bed.getY(c))*1000/depth;
      const y=mix(bed.getZ(a),bed.getZ(b),bed.getZ(c))*1000/depth;
      const d=limit(z,pitched)-Math.abs(x);
      if (d<97 || Math.abs(z)>499) continue;
      const folds=sin(x*.017+1.9*sin(z*.032))+cos(z*.039+1.6*sin(x*.014))+sin(x*.041+z*.037);
      if (folds<.96-rnd()*.64 && d>227) continue;
      const v0=rnd()*PI*2, hue=grass[(rnd()*grass.length)|0];
      const len=2.8+rnd()*3.8+(d<220?4:0);
      for(let n=0;n<3;n++){
        const angle=v0+n*1.51;
        blade(x+cos(angle)*1.2,z+sin(angle)*1.2,y-.33,angle,len*(.6+.5*rnd()),
          .34+rnd()*.58,1.4+rnd()*1.8,hue,0,len*.68,v0,2,.84,.09);
      }
    }
  }
  const geo=new BufferGeometry();
  geo.setAttribute("position",new Float32BufferAttribute(positions,3));
  geo.setAttribute("color",new Float32BufferAttribute(colors,3));
  geo.setAttribute("flex",new Float32BufferAttribute(flex,4));
  geo.setIndex(indices);
  geo.computeVertexNormals();
  geo.computeBoundingSphere();
  return geo;
}

export function GroveWind({pitched,small,enabled,ground,width,depth}:{
  pitched:boolean;small:boolean;enabled:boolean;ground:BufferGeometry;width:number;depth:number;
}) {
  const geo=useMemo(()=>understory(pitched,small,ground,width,depth),[pitched,small,ground,width,depth]);
  const gust=useGroveBreeze(enabled&&!small);
  useEffect(()=>()=>geo.dispose(),[geo]);
  const bend=useMemo<Material["onBeforeCompile"]>(()=>shader=>{
    shader.uniforms.uGust=gust;
    shader.vertexShader="uniform float uGust; attribute vec4 flex;\n"+shader.vertexShader
      .replace("#include <beginnormal_vertex>",`
        #include <beginnormal_vertex>
        float front=uGust*1.82-.43-(position.x*.00037+position.z*.00034+.5);
        float wave=exp(-front*front*62.)-.28*exp(-pow(abs(front-.192),2.)*110.);
        float flutter=sin(flex.y+position.z*.048+front*22.);
        float pressure=wave*(.82+.18*flutter)*smoothstep(.0,.09,uGust)*(1.-smoothstep(.9,1.,uGust));
        float tip=pressure*flex.x;
        objectNormal.x-=objectNormal.y*tip*.022;
        objectNormal.z+=objectNormal.y*tip*.016;
      `)
      .replace("#include <begin_vertex>",`
        #include <begin_vertex>
        transformed+=vec3(tip,-abs(tip)*.12,tip*(.37+flutter*.21));
        vColor*=1.+pressure*(.18+.44*flex.z);
      `);
  },[gust]);
  return <mesh geometry={geo} receiveShadow raycast={()=>undefined}>
    <meshStandardMaterial vertexColors side={DoubleSide} roughness={.86} metalness={.02} onBeforeCompile={bend}/>
  </mesh>;
}
