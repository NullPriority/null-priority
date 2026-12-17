import {brass, gold, ink, metal, shine, sides, type Sculpt, type V} from "../characters/sculpt";

const {PI,sin,cos}=Math;
function step(n:number){
  const u=Math.max(0,Math.min(1,n));
  return u*u*(3-2*u);
}

// An overhead carriage shuttles one strapped cargo chest between the two
// timber piers. The hoist pays out only after the trolley stops.
export function harborCrane(m:Sculpt) {
  const oak=metal("#91513a"), teal=metal("#195768");
  const x=12;
  for(const s of sides) {
    const z=99*s;
    for(const side of sides) {
      const post=x+side*14;
      m.line(teal,[[post,1,z],[post,47,z]],2.65);
      m.line(brass,[[post,34,z],[x,47,z]],1.35);
      m.gem(gold,[post,48,z],[2.8,2.6,2.8]);
    }
    m.line(brass,[[x-14,47,z],[x+14,47,z]],2.2);
    for(let i=-3;i<=3;i++){
      m.sweep(i%2?oak:brass,[[x-13,24,z+i*4,1.92,1],[x+13,24,z+i*4,1.92,1]],1,6,[0,1,0],1);
    }
    m.sweep(brass,[[x+4*s,47,-107,1.24],[x+4*s,47,107,1.24]],1,8,[0,1,0],1);
  }
  const carriage=m.branch("travelling crane",[x,45,-99]);
  carriage.loft(teal,[[-2,6,7],[2,7,9],[6,5,7],[6,0,0]]);
  for(const s of sides)carriage.gem(shine("#ffca71"),[s*6,3,0],[1.45,1.65,2.2]);
  const wire=carriage.branch("lifting cables");
  const crate=carriage.branch("bonded cargo");
  crate.loft(oak,[[0,6,8],[1,8,9],[10,8,9],[11,7,8],[11,0,0]],undefined,undefined,8,1);
  for(const s of sides){
    wire.line(ink,[[s*4,0,0],[s*4,-1,0]],.48);
    crate.line(gold,[[s*4,11,-7],[s*4,12,0],[s*4,11,7]],.72);
    crate.bezel(brass,[0,5,s*3],8,7,.95,[0,0,0],10);
  }
  crate.gem(shine("#59c5bc",.4),[0,11,0],[2,1.3,3]);
  wire.close();crate.close();carriage.close();
  return (time:number)=>{
    const cycle=time%24, t=cycle%12;
    const height=step((t-1)/2.35)-step((t-8.45)/2.35);
    const trip=step((t-3.35)/5.1);
    const dz=(cycle<12?1:-1)*(198*trip-99);
    const sway=.07*sin(trip*PI*3)*sin(trip*PI);
    carriage.bone.position.z=dz;
    wire.bone.scale.y=8.8-height*6;
    wire.bone.rotation.x=sway;
    crate.bone.position.set(0,-20+6*height,-sway*wire.bone.scale.y);
    crate.bone.rotation.x=sway;
  };
}

// The two sides of each ice fracture are sampled from the same cut line.
// Split, bob and return along those edges rather than spawning new floes.
export function driftIce(m:Sculpt){
  const slabs: {body:Sculpt["bone"];i:number;side:number;z:number}[]=[];
  for(const side of sides)for(let i=0;i<6;i++){
    const cuts=side===1?[-172,-141,-120,-89,-67,-47,-24]:[-172,-153,-115,-97,-76,-40,-24];
    const z=(cuts[i+1]+cuts[i])/2;
    const group=m.branch("calving shelf",[side*22,21,z]);
    // Fractures meet at the same edge on neighbouring slabs. Taper
    // each towards the current, with more mass along the old bank.
    const corner=(k:number,u:number)=>cuts[k]+(k===0||k===6?0:sin(2.13*k+side)*12*(u-.5))-z;
    const shape=(u:number,v:number):V=>{
      const n=corner(i,u)*(1-v)+corner(i+1,u)*v;
      const cut=-14+3.4*sin((n+z)*.14+side)+1.2*cos(.47*(n+z));
      return [side*(cut+(9-cut)*u),2+u*(2.1+1.1*cos(i*2))+.56*sin(n*.13),n];
    };
    const point=(a:V)=>group.bone.position.clone().set(...a);
    group.grid(i%2?"#96d8eb":"#7ebcd7",7,12,(u,v)=>point(shape(u,v)),
      (u,v)=>.86+.11*sin(u*3.6+v*6.3+i)+.19*v,false,false);
    group.grid("#4e9db7",12,3,(u,v)=>{
      const a=point(shape(0,u));
      a.y-=7*(1-v);return a;
    },undefined,false,false);
    for(const edge of [0,1]){
      group.grid("#356984",7,3,(u,v)=>{
        const a=point(shape(u,edge));a.y-=7*(1-v);return a;
      },undefined,false,false);
    }
    group.sweep("#e0f7ff",Array.from({length:13},(_,k)=>[...shape(0,k/12),.57]),1,5,[0,1,0],1);
    const seam:V[]=[shape(.95,.26),shape(.63,.42),shape(.44,.34),shape(.19,.61)];
    group.sweep("#4e8db2",seam.map(([x,y,v],k)=>[x,y+.08,v,.43-k*.11]),1,6,[0,1,0],1);
    for(let j=0;j<3;j++){
      const [x,y,v]=shape(.59+.16*j,.75+.1*sin(i+j));
      const height=3+3*cos(i+j*1.3);
      group.gem(j===1?"#9ccade":"#defaff",[x,y,v],[2+j*.5,height,3],.22*side,5);
    }
    slabs.push({body:group.close(),i,side,z});
  }
  return (time:number,energy:number)=>{
    for(const {body,i,side,z} of slabs){
      const t=(time+14-i*.48)%18;
      const spread=step(t/2.2)*(1-step((t-7)/5));
      const move=Math.max(spread,energy);
      body.position.set(side*(22+move*(3+2*sin(i))),21+.5*move*sin(time*2.3+i),z+1.3*move*sin(i+time));
      body.rotation.y=.11*move*sin(i*5+time*.75);
      body.rotation.z=side*.14*move;
    }
  };
}
