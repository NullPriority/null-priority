import { Group, Mesh } from "three";
import { Sculpt, brass, enamel, gold, ink, metal, shine, tau, type V } from "../characters/sculpt";
import type { LivingSet } from "./livingTypes";

function transitScope(left: Group) {
  const mount = new Group();
  mount.name = "Meridian transit telescope";
  mount.position.z = -195;
  left.add(mount);
  const dial = new Sculpt(mount,enamel(),"small");
  const flat: V = [Math.PI/2,0,0];
  const patina = metal("#356765");
  const glass = shine("#337fba",.42);
  const star = shine("#bce4ff",.78);
  dial.loft(ink,[[0,32,32],[2,32,32],[4,28,28],[4,0,0]],undefined,undefined,32,1);
  dial.bezel(brass,[0,2,0],31,31,1.15,flat);
  dial.bezel(patina,[0,4,0],21,21,1.6,flat);
  for(let i=0;i<36;i++){
    if(i===13)continue;
    const a=tau*i/36;
    const tip=(r:number):V=>[r*Math.sin(a),4.2,r*Math.cos(a)];
    dial.sweep(i%3?brass:gold,[[...tip(i%3?25:22),.62],[...tip(28),.62]],1,5,[0,1,0],1);
  }
  const fork=dial.branch("Azimuth bearing");
  fork.loft(brass,[[4,18,18],[6,18,18],[8,14,14],[8,0,0]],undefined,undefined,24,1);
  fork.bezel(gold,[0,6,0],18,18,.7,flat);
  fork.sweep(gold,[[0,7,14,2.6],[0,6,26,.2]],1,8,[1,0,0],1);
  for(const side of [-1,1]){
    fork.sweep(patina,[[8*side,7,0,5,7],[14*side,14,0,3,5],[15*side,24,0,2,3],[15*side,35,0,3,5]]);
    fork.line(gold,[[12*side,8,0],[17*side,15,0],[17*side,25,0],[18*side,35,0]],.9);
    fork.oval(brass,[15*side,35,0],[4,6,6]);
    fork.bezel(gold,[18*side,35,0],4,4,.8,[0,Math.PI/2,0]);
    fork.gem(star,[19*side,35,0],[2,2,2]);
  }
  fork.line(brass,[[-15,35,0],[15,35,0]],2);
  const tube=fork.branch("Altitude trunnion",[0,35,0]);
  tube.loft(patina,[[-16,0,0],[-16,5,5],[-12,6,6],[-3,7,7],[4,7,7],[20,9,9],[22,11,11],[30,11,11],[30,0,0]],undefined,undefined,24,1);
  for(const [y,r] of [[-15,5],[-10,6],[-3,7],[3,7],[19,9],[22,11],[29,11]]){
    tube.bezel(y===29?gold:brass,[0,y,0],r,r,1,flat);
  }
  for(let i=0;i<10;i++){
    const a=tau*i/10;
    tube.line(brass,[[7*Math.sin(a),3,7*Math.cos(a)],[9*Math.sin(a),19,9*Math.cos(a)]],.62);
  }
  tube.oval(ink,[0,30,0],[10.9,.6,10.9]);
  tube.oval(glass,[0,30.4,0],[9.3,2.4,9.3]);
  tube.bezel(gold,[0,30.4,0],9.6,9.6,.65,flat);
  const glint=tube.branch("Objective reflection");
  glint.oval(star,[0,0,0],[1.2,.4,2.1]);
  const focus=tube.branch("Rack focus");
  focus.loft(brass,[[-25,0,0],[-25,4,4],[-23,4,4],[-22,3,3],[-11,3,3]],undefined,undefined,16,1);
  focus.bezel(ink,[0,-25,0],3.7,3.7,1,flat);
  focus.close();
  glint.close();
  tube.close();
  fork.close();
  dial.close();
  mount.traverse(o=>{if(o instanceof Mesh)o.castShadow=false;});
  return (year:number,moon:number)=>{
    const altitude=.69+.32*Math.cos(year);
    fork.bone.rotation.y=.93*Math.sin(year);
    tube.bone.rotation.x=Math.PI/2-altitude;
    focus.bone.position.y=1.8*Math.sin(moon);
    const x=4*Math.sin(year),z=-3*Math.cos(year);
    glint.bone.position.set(x,30.4+2.4*Math.sqrt(1-(x*x+z*z)/(9.3**2)),z);
  };
}

export function enrich(set: LivingSet): void {
  const track = set.route && transitScope(set.route.left);
  const foot = new Group();
  foot.name = "Tellurion";
  foot.position.z = 254;
  set.root.add(foot);
  const base = new Sculpt(foot, enamel(), "small");
  const flat: V = [Math.PI / 2, 0, 0];
  const bronze = metal("#397472");
  const pearl = shine("#bce4ff", .72);

  base.loft(ink, [[.15,32,32],[2,31,31],[4,27,27],[4,0,0]], undefined, undefined, 32, 1);
  base.bezel(brass,[0,2,0],30,30,1.45,flat);
  base.bezel(bronze,[0,4,0],24,24,1.2,flat);
  for (let i=0; i<24; i++) {
    if (i===17) continue;
    const a = tau*i/24;
    const tick = (r:number):V => [Math.sin(a)*r,4.2,Math.cos(a)*r];
    base.sweep(i%6 ? brass : gold,[[...tick(i%6 ? 25 : 19),.65],[...tick(27),.65]],1,5,[0,1,0],1);
  }
  base.loft(brass,[[4,9,9],[6,7,7],[7,3,3],[16,2,2]],undefined,undefined,16,1);
  base.oval(shine("#ffad46",.85),[0,20,0],[7,7,7]);
  base.bezel(gold,[0,20,0],7,7,.55,flat);
  base.oval(gold,[0,27,0],[1.4,1.4,1.4]);

  const year = base.branch("Counterweighted solar arm");
  year.line(brass,[[-21,9,0],[24,9,0]],1.8,1,9,1);
  year.bezel(gold,[0,9,0],4,4,1.6,flat);
  year.oval(bronze,[-20,9.8,0],[7,4,5]);
  year.bezel(gold,[-20,10,0],7,5,.75,flat);
  year.gem(pearl,[-20,14,0],[2,1.5,2]);
  year.line(gold,[[24,9,0],[24,20,0]],1.5);
  year.oval(shine("#398cc9",.36),[24,20,0],[6,6,6]);
  year.bezel(brass,[24,20,0],6,6,.65,[1.2,0,.38]);
  year.oval(pearl,[24,25,0],[3,1.6,3]);

  // The lunar crank rides above the annual arm and below the globe.
  const month = year.branch("Lunar crank",[24,12.5,0]);
  month.bezel(gold,[0,0,0],2.4,2.4,.95,flat,14);
  month.line(bronze,[[0,0,0],[10,0,0],[11,1,0],[11,7.5,0]],1);
  month.oval(pearl,[11,7.5,0],[3.4,3.4,3.4]);
  month.close();
  year.close();
  base.close();
  foot.traverse(o => { if (o instanceof Mesh) o.castShadow = false; });

  const previous = set.pose;
  set.ambient = true;
  set.pose = (time,kind,p,story=0,turn=0) => {
    previous(time,kind,p,story,turn);
    const phase = tau*story/10;
    const advance = kind==="touch" ? .23*Math.sin(Math.PI*p)**2 : 0;
    year.bone.rotation.y = phase-.9+advance;
    month.bone.rotation.y = 2*year.bone.rotation.y+Math.PI;
    track?.(year.bone.rotation.y,month.bone.rotation.y);
  };
  set.pose(0,"rest",0);
}
