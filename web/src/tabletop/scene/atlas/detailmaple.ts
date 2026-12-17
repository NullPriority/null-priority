import { Group } from "three";
import { Sculpt, enamel, brass, gold, ink, sides, tau, type V } from "../characters/sculpt";
import type { LivingSet } from "./livingTypes";

const { sin, cos, PI } = Math;
const cream = "#ffe3b2", slate = "#243040", red = "#de371c";

export function enrich(set: LivingSet): void {
  const snag = new Sculpt(new Group(), enamel(), "small");
  snag.bone.position.set(-6, 0, -176);
  snag.bone.rotation.y = .67;
  snag.bone.scale.setScalar(1.25);
  set.root.add(snag.bone);
  snag.loft("#623425", [
    [1, 20, 21, 35], [25, 15, 16, 35], [50, 14, 14, 35],
    [75, 14, 14, 35], [82, 13, 13, 35], [82, .1, .1, 35],
  ], undefined, (u,v) => .74 + .18 * cos(13*tau*u + v*2), 32, 1);
  const flat: V = [PI/2, 0, 0];
  snag.oval("#cd8650", [0,82,35], [12.8,.7,12.8]);
  for (const r of [3,6,10])
    snag.bezel("#995432", [1,82.6,35], r, r*.94, .42, flat);
  for (const h of [30,35]) {
    snag.bezel(brass,[0,h,35],15,15.6,1.7,flat);
    snag.bezel(gold,[0,h+1,35],15,15.6,.55,flat);
  }
  snag.sweep("#70402c", [[0,32,30,10],[0,39,9,7],[0,41,-8,5],[3,39,-21,.4]],1,10,[0,1,0]);
  snag.oval("#d69449",[0,70,21.3],[4.6,5.7,1]);
  snag.oval(ink,[0,70,20.5],[2.8,3.5,.65]);
  for (const s of sides) {
    snag.line("#895537",[[3,51,0],[3,46,0],[3,45,5]],1.3,s);
    snag.line(brass,[[3,46,0],[5,45,-3],[5,44,-4]],.7,s);
  }
  for (let i=0;i<11;i++) {
    const a = i*tau/11;
    const x = 3.6*cos(a), y = 70+4.4*sin(a);
    snag.sweep(i%3 ? "#eda963" : "#ad6036", [
      [x,y,21.7,.84],[x,y,20.3,.71],[x*1.21,y+1.6*sin(a),19.5+.6*cos(4*a),.05],
    ],1,5,[0,1,0],1);
  }
  snag.close();

  // The ankles stay on the branch. The back arches up from the rump,
  // leaving the shoulder free to drive the head straight into the bore.
  const bird = snag.branch("Maple drummer",[0,47,0]);
  bird.loft(slate,[
    [-1,.2,.2,-8],[2,5,5,-6],[7,8,8,-4],[13,8.7,8.8,-2],
    [17,7.4,7.6,-1],[22,5.1,5.5,0],[25,2,3,0],
  ]);
  bird.loft("#ead6b5",[
    [2,.1,.1,-2],[6,4,3,1],[12,6,4,3.2],[16,5.6,4.1,3.7],
    [21,3.6,2.9,3.1],[23,.1,.1,2],
  ]);
  const up: V = [0,1,0];
  for (const s of sides) {
    // Stiff paired tail quills and the overlapping vanes of the folded wing.
    for (let i=0;i<3;i++) {
      const x = 1.2+2*i;
      bird.sweep(i===2 ? "#cdbfa7" : i ? "#344454" : "#182537", [
        [x*.6,7,-7,1,.65],[x,5,-14,1.8,1],[x*1.22,1,-24+i*2,1.6,.68],
        [x*1.45,-2,-32+i*3,.12,.18],
      ],s,7,up);
    }
    bird.sweep("#192636",[
      [5,15,4,.2],[7,14,-2,4,5.7],[7,10,-10,3.7,5],[5,4,-19,2,2],[4,3,-22,.1],
    ],s,10,up);
    for (let i=0;i<6;i++) {
      const x = 4+i*1.15, y = 17-i*1.3;
      bird.sweep(["#475969","#293947","#354c60"][i%3],[
        [x,y,-4,1,.6],[x+1,y-2,-10,1.68,1.13],
        [x+.7,y-6,-17+i*.55,1.3,.76],[x-.8,y-10,-25+i*1.6,.07,.08],
      ],s,7,up,2);
      bird.sweep(i<2 ? cream : "#435566",[
        [x,16-i*.6,1,.5],[x+1,18-i,-4,1.75,1.5],
        [x+1.4,16-i*1.28,-9,1.55,1],[x+1.3,14-i*1.38,-12,.15,.18],
      ],s,7,up,2);
      if(i>=2) bird.oval(cream,[s*(x+1.48),16.96-i*1.28,-9],[.86,.55,1.64],[-.43,0,0],8,4);
    }
    bird.line(cream,[[4.4,23,-1],[5.5,19,-2],[6.3,17,-5],[5,14,-9]],1.32,s);
  }
  bird.close();
  const head = bird.branch("Scarlet crown",[0,23,1]);
  head.loft("#1e2b37",[
    [-7,2,3,1],[-5,5.7,6,1],[-2,7.1,8,0],[2,7,8.1,0],
    [5,5.8,7,-.6],[7,3,4,-1],[7.4,.1,.1,-1],
  ]);
  head.sweep(red,[[0,3,7,.2],[0,5,4,5,2.5],[0,6,-2,6,3.4],
    [0,7,-8,4,2.7],[0,9,-15,.1,.1]],1,12,up);
  for (const s of sides) {
    for(let i=0;i<3;i++) {
      const x = 1+i*1.5;
      head.sweep(i===0 ? "#ff6133" : i===1 ? red : "#ae2622", [
        [x*.7,5,5,.1],[x,8-i*.65,0,1.53,1.1],[x,9-i,-7,1.45,.94],
        [x*1.16,11-i*1.8,-16+i*1.4,.08],
      ],s,7,up);
    }
    head.line(cream,[[3,-2,7],[6,-2,4],[7,-2,0],[6,-3,-5],[4,-5,-6]],1.21,s);
    head.line(cream,[[4,2,6],[6,3,3],[6.5,3,-1],[5,2,-6]],.79,s);
    head.oval(gold,[6.3*s,1,3.7],[1.24,1.55,1.58]);
    head.oval(ink,[6.94*s,1,3.9],[.93,1.22,1.23]);
    head.oval("#fff6dd",[7.59*s,1.6,4.36],[.26,.31,.32],undefined,8,4);
  }
  head.sweep("#ad9579",[[0,0,5,3.4,2.7],[0,0,9,2.65,2],[0,0,17,1,.8],[0,0,19.4,.56,.19]],1,8,up);
  head.sweep("#5b5050",[[0,-1,6,3,1.6],[0,-1,10,2.52,1.13],[0,-.3,19.3,.47,.1]],1,8,up);
  head.close();
  const flakes = Array.from({length:9},(_,i)=>{
    const chip = snag.branch("Bark shaving");
    const r = 1-i%3*.23;
    chip.sweep(i%2 ? "#ffc875" : "#ee994b",[
      [0,0,-2*r,.05],[0,.6,0,r,.37],[.6,0,2*r,.61*r,.23],[.9,-.6,2.5*r,.05],
    ],1,5,up,1);
    return chip.close();
  });
  snag.bone.traverse(o => { o.castShadow = false; });

  const forage = set.route && nectar(set.route.left);
  const base = set.pose;
  const beats = [.94,1.39,1.82,2.21,4.83,5.32,5.74];
  const smooth = (x:number) => {
    const u = Math.max(0,Math.min(1,x));
    return u*u*(3-2*u);
  };
  set.ambient = true;
  set.pose = (time,kind,progress,story=0,turn) => {
    base(time,kind,progress,story,turn);
    forage?.(story);
    const t = story % 8;
    let drive = 0, wind = 0;
    for (const beat of beats) {
      const d = t-beat;
      if (d < -.26 || d > .19) continue;
      const strike = smooth((d+.106)/.106);
      wind += smooth((d+.26)/.154)*(1-strike);
      drive += strike*(1-smooth((d-.026)/.164));
    }
    const listen = sin(PI*smooth((t-2.5)/2))**2;
    const glance = sin(PI*smooth(((t+2)%8)/2.6))**2;
    const pitch = (.32+.036*sin(t*tau/8))*(1-drive)+.18*wind;
    bird.bone.rotation.x = -pitch;
    head.bone.position.z = 1-2.5*(1-drive)-wind;
    head.bone.rotation.set(pitch*.87-.24*listen,.93*listen-.87*glance,.34*listen+.19*glance);
    // Three alternating volleys let the previous chips finish falling.
    flakes.forEach((chip,i)=>{
      const lane = Math.floor(i/3);
      let hit = lane;
      while(hit+3<beats.length && beats[hit+3]<=t) hit+=3;
      const d = t-beats[hit];
      const u = Math.max(0,Math.min(1,d/(.69+.07*(i%3))));
      const side = (hit+i)%2 ? -1 : 1;
      chip.position.set(side*(2+(15+5*(i%3))*u),70+(14+16*sin(4*i+hit))*u-79*u*u,20-(11+14*(i%3))*u);
      chip.rotation.set(10*u,i+7*u,side*8*u);
      chip.scale.setScalar(Math.min(1,u*32,(1-u)*6));
      chip.visible = u>0 && u<1;
    });
  };
  set.pose(0,"rest",0);
}

// Both trumpet mouths face down the same approach. The bill clears the
// flared petals before a lateral dart, then seats along the new tube axis.
function nectar(left: Group) {
  const plant = new Sculpt(new Group(), enamel(), "small");
  plant.bone.position.z = 84;
  left.add(plant.bone);
  const up: V = [0,1,0];
  const jade = "#18766a", pine = "#153c40";
  for (const s of sides) {
    const y = 51+8*s, z = 6*s;
    plant.sweep("#547143",[[0,0,12,2],[4,17,15,1.5],[12,y-6,z+19,1],[14,y,z+11,.85]],s);
    for(let i=0;i<4;i++){
      const h = 6+i*5;
      plant.sweep(i%2 ? "#597845" : "#335948",[
        [h*.27,h,14,.6],[11,h+6,11-4*i,4,1.7],
        [19,h+9,7-6*i,5,1.5],[27-i,h+7,-8*i,.1],
      ],s,10,up);
    }
    plant.sweep("#c34027",[[14,y,z+14,.7],[14,y,z+9,3],[14,y,z+4,4],[14,y,z+2,5]],s,14,up);
    for(let i=0;i<6;i++){
      const a=i*tau/6;
      plant.oval(i%2 ? "#ff9451" : "#f26437",[14*s+5*cos(a),y+5*sin(a),z+1],[5,3.3,1.65],[0,0,a]);
      plant.oval(gold,[14*s+2.5*cos(a),y+2.5*sin(a),z],[.82,.82,1.8]);
    }
    plant.oval("#772621",[14*s,y,z+1],[2.6,2.6,.7]);
  }
  plant.close();
  const hum = plant.branch("Copper throat");
  hum.oval(jade,[0,-4,-4],[5.8,6.1,11],[-.69,0,0]);
  hum.oval("#f4dba7",[0,-6,-1],[4.4,4,8],[-.69,0,0]);
  hum.oval("#158777",[0,0,4],[5.4,5.5,6]);
  hum.oval("#bf3928",[0,-3.3,5],[4.8,3.5,4.4]);
  hum.sweep(ink,[[0,0,8,1.25],[0,0,13,.81],[0,0,25,.18]],1,9,up);
  const tail = hum.branch("Forked rudder",[0,-8,-9]);
  const wings = sides.map(s=>{
    hum.oval(cream,[4.8*s,.35,3],[.65,1,2.8]);
    hum.oval(ink,[4.6*s,.65,5.8],[.95,1.25,1.25]);
    hum.oval("#fff5dc",[5.34*s,1.1,6.2],[.25,.3,.3]);
    for(let i=0;i<3;i++){
      const x=1+2*i;
      tail.sweep(i===2 ? pine : jade,[[x*.3,0,0,.6],[x,-3,-5,1.6,.8],
        [x*1.45,-7,-11-i*2,1.65,.5],[x*1.6,-8,-13-i*2,.1]],s,8,up);
    }
    const w=hum.branch("Sculling wing",[s*4,-2,-2]);
    w.oval(pine,[s*6,0,-1],[8,1.65,4]);
    for(let i=0;i<7;i++){
      const reach=23-i*1.8;
      w.sweep(["#345364","#526677","#314153"][i%3],[
        [4,0,2-i,.7],[10,.3,2-i*1.34,1.9,.72],
        [reach*.86,.85,-1-i*1.52,1.55,.55],[reach,1,-3-i*1.52,.08],
      ],s,8,up);
    }
    w.oval(jade,[s*6,1,0],[7,1.1,3]);
    return {s,joint:w.close()};
  });
  tail.close();
  hum.close();
  plant.bone.traverse(o=>{o.castShadow=false;});
  return (story:number)=>{
    const t=story%10, side=t<5 ? -1 : 1, u=t%5;
    const ease=(a:number,b:number)=>.5-.5*cos(PI*Math.max(0,Math.min(1,(u-a)/(b-a))));
    const travel=ease(2.37,4.1);
    const lane=side*(1-2*travel);
    const free=ease(1.7,2.76)-ease(3.83,5);
    const arc=sin(PI*travel);
    const beat=tau*5.8*t+.36*sin(tau*t*.7);
    hum.bone.position.set(lane*14+free*2*sin(4*t),
      51+8*lane+free*(5+arc*12+2*sin(5*t))+.22*sin(2*beat),
      6*lane-24+cos(tau*t)*.86-free*(22+4*sin(3*t)));
    hum.bone.rotation.set(.18*free,-side*.39*arc,side*.3*sin(tau*travel));
    tail.bone.rotation.x=.14*sin(5*tau*t/10)-.38*free;
    for(const {s,joint} of wings){
      joint.rotation.set(.55*cos(beat),s*(.29+.64*sin(beat)),s*(.23+.52*sin(2*beat+.4)),"YZX");
    }
  };
}