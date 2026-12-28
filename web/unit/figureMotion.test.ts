import assert from "node:assert/strict";
import test from "node:test";
import {appointment,cameoLength,nextIdle} from "../src/tabletop/scene/characters/cameoClock.ts";
import { Group, type Object3D } from "three";
import { figures, presets, type Figure } from "../src/tabletop/motion/figureCatalog.ts";
import { advanceCue, beginCue, holdPose } from "../src/tabletop/scene/characters/poseTransition.ts";
import { followVisitor } from "../src/tabletop/scene/characters/motion/watch.ts";
import { perform, watchTable, type Rig } from "../src/tabletop/scene/characters/motion.ts";

// Run the production pose code with the joint hierarchy alone. No canvas or
// animation clock is needed to sample either side of a gesture boundary.
function figureRig(id:Figure) {
  const torso=new Group(), head=new Group(), chest=new Group();
  chest.position.y=.62;
  torso.add(chest);
  chest.add(head);
  const arms=[-1,1].map(s=>{
    const socket=new Group(), upper=new Group(), lower=new Group(), palm=new Group();
    const mantle=new Group(), curl=new Group();
    socket.position.set(.33*s,-.38,0);
    lower.position.y=-.26;
    palm.position.y=-.31;
    chest.add(socket);
    socket.add(upper,mantle);
    upper.add(lower);
    lower.add(palm);
    palm.add(curl);
    const flex=(value:number)=>{palm.userData.grip=value;};
    return {id,s,anchor:socket.position.y,socket,mantle,upper,lower,palm,curl,flex};
  });
  const paired=()=>[-1,1].map(s=>{
    const joint=new Group();
    joint.position.x=.12*s;
    head.add(joint);
    return joint;
  });
  const eyes=paired();
  for(const eye of eyes)eye.userData.closeLid=(value:number)=>{eye.userData.blink=value;};
  const rig:Rig={id,torso,head,arms,eyes,ears:paired(),wings:paired(),fringe:paired(),brows:paired(),stones:[]};
  const pose=(bodyOnly=false)=>{
    const values:number[]=[];
    const collect=(joint:Object3D)=>{
      values.push(...joint.position.toArray(),...joint.quaternion.toArray(),...joint.scale.toArray(),
        joint.userData.blink??0,joint.userData.grip??0);
    };
    if(bodyOnly)for(const arm of arms)arm.socket.traverse(collect);
    else torso.traverse(collect);
    assert.ok(values.every(Number.isFinite));
    return values.map(x=>Math.round(x*1e8)||0);
  };
  perform(rig,"idle",0);
  return {rig,pose};
}

test("every figure returns to its own resting pose after a gesture, recoil or glance",()=>{
  for(const id of figures){
    const {rig,pose}=figureRig(id);
    const rest=pose();
    for(const direction of [-1,1]){
      for(const name of [...presets,"hit","nod"]){
        watchTable(rig,.417,direction);
        perform(rig,name,0,direction);
        assert.deepEqual(pose(),rest,id+" begins "+name);
        for(const t of [.12,.32,.56,.78]){perform(rig,name,t,direction);pose();}
        perform(rig,name,1,direction);
        assert.deepEqual(pose(),rest,id+" ends "+name);
      }
      for(const brief of [false,true]){
        watchTable(rig,.32,direction,brief);
        const turn=pose();
        assert.notDeepEqual(turn,rest,id);
        watchTable(rig,.32,direction,brief);
        assert.deepEqual(pose(),turn,id+" must not accumulate rotations");
        watchTable(rig,1,direction,brief);
        assert.deepEqual(pose(),rest,id);
      }
    }
  }
});

test("contact starts at the displayed pose, even during a second hit or a blink",()=>{
  for(const id of figures){
    const {rig,pose}=figureRig(id);
    for(const action of [...presets,"watch"]){
      const current=action==="watch"?undefined:beginCue(rig,undefined,action,0,false);
      if(current){
        advanceCue(rig,current,0);
        advanceCue(rig,current,435);
      }else watchTable(rig,.421,1);
      const start=pose();
      const hit=beginCue(rig,current,"hit",437,!current,-1);
      assert.deepEqual(pose(),start);
      advanceCue(rig,hit,441);
      assert.deepEqual(pose(),start,id+" interrupted "+action);
      advanceCue(rig,hit,547);
      const peak=pose();
      assert.notDeepEqual(peak,start);
      assert.ok(rig.head.rotation.x<-.12,id+" reads contact before wrists settle");
      advanceCue(rig,hit,547);
      assert.deepEqual(pose(),peak,"sampling must not accumulate");
      const again=beginCue(rig,hit,"hit",548,false);
      advanceCue(rig,again,554);
      assert.deepEqual(pose(),peak,id+" repeat impact");
      advanceCue(rig,again,850);
      assert.equal(again.blend,undefined);
      assert.equal(advanceCue(rig,again,1200),undefined);
    }
  }
});

test("a wrist never flips when applause or recoil interrupts a raised hand",()=>{
  for(const id of figures){
    const {rig}=figureRig(id);
    for(const name of ["laugh","celebrate","hello","challenge","good_game"] as const){
      for(const next of ["nice_play","hit","challenge","surprise"] as const){
        for(const t of [.2,.4,.8]){
          const current=beginCue(rig,undefined,name,0,false);
          perform(rig,name,t);
          const cue=beginCue(rig,current,next,500,true);
          const last=rig.arms.map(arm=>arm.palm.quaternion.clone());
          for(let ms=0;ms<=260;ms+=10){
            advanceCue(rig,cue,500+ms);
            rig.arms.forEach(({palm},i)=>{
              // Catch a long roll via neutral between two raised hands.
              assert.ok(last[i].angleTo(palm.quaternion)<.38,id+" "+name+" to "+next+" at "+ms);
              last[i].copy(palm.quaternion);
            });
          }
        }
      }
    }
  }
});

test("wrist swing stays in range while roll crosses between gestures",()=>{
  for(const id of figures){
    const {rig}=figureRig(id);
    const forward=["hart","ram","drake","owl"].includes(id)?1:-1;
    const limit=id==="owl"?1.1:id==="ram"||id==="hart"?1.48:id==="drake"?1.53:
      id==="golem"?1.52:["rook","keeper","orrery"].includes(id)?1.27:
      ["fox","lynx","sprout"].includes(id)?1.42:1.36;
    const check=(label:string)=>{
      for(const {palm} of rig.arms){
        const {x,z}=palm.quaternion;
        assert.ok(forward*(1-2*(x*x+z*z))>=Math.cos(limit)-1e-6,id+" "+label);
      }
    };
    for(const from of [...presets,"hit","nod"] as const){
      for(let i=0;i<=60;i++){
        perform(rig,from,i/60);
        check(from);
      }
      for(const to of [...presets,"hit"] as const){
        perform(rig,from,.44);
        const cue=beginCue(rig,undefined,to,0,true);
        for(let ms=0;ms<=260;ms+=10){
          advanceCue(rig,cue,ms);
          check(from+" to "+to);
        }
      }
    }
  }
});

test("a visitor can interrupt a stretch and leave without snapping back to rest",()=>{
  for(const id of figures){
    const {rig,pose}=figureRig(id);
    const rest=pose();
    watchTable(rig,.41,1,true,3);
    const stretch=pose(), arrive=holdPose(rig,false);
    followVisitor(rig,1,-3,1);
    arrive(0);
    assert.deepEqual(pose(),stretch,id);
    followVisitor(rig,1,-3,1);
    assert.equal(arrive(260),false);
    const looking=pose(), leave=holdPose(rig,false);
    assert.notDeepEqual(looking,rest);
    perform(rig,"idle",0);
    leave(0);
    assert.deepEqual(pose(),looking,id);
    perform(rig,"idle",0);
    leave(260);
    assert.deepEqual(pose(),rest,id);
  }
});

test("a new emote protects the first recoil and only the latest fresh gesture follows it",()=>{
  const {rig,pose}=figureRig("elf");
  const hit=beginCue(rig,undefined,"hit",45,false);
  advanceCue(rig,hit,50);
  assert.equal(beginCue(rig,hit,"celebrate",62,false),hit);
  assert.equal(beginCue(rig,hit,"thanks",117,false),hit);
  advanceCue(rig,hit,157);
  assert.equal(hit.name,"hit");
  assert.ok(rig.head.rotation.x<-.18);
  advanceCue(rig,hit,344);
  const recovery=pose();
  advanceCue(rig,hit,345);
  assert.equal(hit.name,"thanks");
  assert.deepEqual(pose(),recovery);
  advanceCue(rig,hit,912);
  const bow=pose();
  perform(rig,"thanks",.45);
  assert.deepEqual(pose(),bow);

  const burst=beginCue(rig,undefined,"hit",1100,false);
  advanceCue(rig,burst,1100);
  beginCue(rig,burst,"hello",1170,false);
  advanceCue(rig,burst,1280);
  const last=beginCue(rig,burst,"hit",1280,false);
  advanceCue(rig,last,1280);
  advanceCue(rig,last,1590);
  assert.equal(last.name,"hit");
  assert.equal(last.pending,undefined);
  assert.equal(advanceCue(rig,last,1901),undefined);
});

test("a nod leaves the shoulders, forearms and fingers at rest",()=>{
  for(const id of figures){
    const {rig,pose}=figureRig(id);
    const rest=pose(true);
    const chin=rig.head.rotation.x;
    perform(rig,"nod",.5);
    assert.ok(rig.head.rotation.x>chin,id);
    assert.deepEqual(pose(true),rest,id);
  }
});

test("wrists stay below the bust at rest and rise for a wave",()=>{
  for(const id of figures){
    if(id==="hart"||id==="ram"||id==="owl"||id==="drake")continue;
    const {rig}=figureRig(id);
    const heights=()=>{
      rig.torso.updateMatrixWorld();
      return rig.arms.map(arm=>arm.palm.matrixWorld.elements[13]);
    };
    for(const brief of [false,true])for(let i=0;i<=24;i++){
      watchTable(rig,i/24,1,brief);
      assert.ok(heights().every(y=>y<-.72),id+" hanging wrists");
    }
    perform(rig,"hello",.48);
    assert.ok(heights().some(y=>y>-.45),id+" lifted wrist");
    perform(rig,"hello",1);
    assert.ok(heights().every(y=>y<-.72),id+" settled wrists");
  }
});

test("Eclipse Golem shutters expand, counter-rotate and latch for every signature gesture",()=>{
  const {rig}=figureRig("orrery");
  const ray=new Group(), ring=new Group(), eye=new Group();
  ray.name="sun-ray";ray.userData.angle=0;
  ring.name="sun-ring";eye.name="sun-eye";
  rig.stones.push(ray,ring,eye);
  for(const gesture of ["celebrate","hello","think"]){
    perform(rig,gesture,.4);
    assert.ok(Math.hypot(ray.position.x,ray.position.y-.02)>.15);
    assert.ok(ray.rotation.z>1);
    assert.equal(ray.rotation.z,-ring.rotation.z);
    assert.ok(eye.scale.x>1.3);
    for(const reset of [gesture,"idle"]){
      perform(rig,gesture,.67);
      perform(rig,reset,reset==="idle"?0:1);
      assert.ok(ray.position.length()===.02 && ray.rotation.z===0);
      assert.equal(eye.scale.x,1);
      assert.equal(rig.head.position.y,-.18);
    }
  }
});

test("rare table idles stagger, ignore hidden time, and skip catch-up bursts",()=>{
  const stage={freeAt:0};
  const seats=Array.from("ABCD",seat=>appointment(seat,stage));
  seats.forEach((ticket,i)=>{
    const first=(54+i*1.5)*60000;
    ticket.visibility(0,true);
    ticket.visibility(1000,false);
    assert.equal(ticket.claim(9_000_000),false);
    ticket.visibility(9_001_000,true);
    assert.equal(ticket.claim(9_000_000+first-1),false);
    assert.equal(ticket.claim(9_000_000+first),true);
  });
  const now=100_000_000;
  assert.equal(seats[0].claim(now),true);
  assert.equal(seats[1].claim(now+cameoLength),false);
  assert.equal(seats[1].claim(now+15000),true);
  assert.equal(seats[0].claim(now+3_599_999),false);
  assert.equal(seats[0].claim(now+3_600_000),true);
});

test("any manual gesture or contact immediately retires the rare prop",()=>{
  for(const id of figures){
    const {rig}=figureRig(id);
    rig.cameo=new Group();
    for(const name of [...presets,"hit","idle"]){
      rig.cameo.visible=true;
      perform(rig,name,0);
      assert.equal(rig.cameo.visible,false,id+" "+name);
    }
  }
});

test("short visits vary without immediate repeats and return cleanly to rest",()=>{
  let last=-1;
  for(let seed=0;seed<500;seed++){
    const routine=nextIdle(last,seed);
    assert.ok(routine>=0&&routine<4&&routine!==last);
    last=routine;
  }
  for(const id of figures){
    const {rig,pose}=figureRig(id);
    const rest=pose(),seen=new Set<string>();
    for(let routine=0;routine<4;routine++){
      watchTable(rig,.32,1,true,routine);
      const start=pose();
      seen.add(JSON.stringify(start));
      watchTable(rig,.32,1,true,routine);
      assert.deepEqual(pose(),start);
      watchTable(rig,1,1,true,routine);
      assert.deepEqual(pose(),rest);
    }
    assert.equal(seen.size,4,id);
  }
});

test("Glim laughs in diminishing breaths with a steady base and a free face",()=>{
  const {rig,pose}=figureRig("goblin");
  rig.jaw=new Group();
  rig.head.add(rig.jaw);
  const rest=pose();
  const peaks:number[]=[];
  let last=0, rising=false;
  for(let frame=0;frame<=120;frame++){
    perform(rig,"laugh",frame/120);
    rig.torso.updateMatrixWorld(true);
    const mouth=rig.jaw.rotation.x;
    if(mouth<last && rising && last>.08)peaks.push(last);
    rising=mouth>last;
    last=mouth;
    assert.ok(Math.abs(rig.torso.position.y+.62)<.03);
    assert.ok(Math.abs(rig.torso.rotation.z)<.055);
    for(const arm of rig.arms)assert.ok(arm.palm.matrixWorld.elements[13]<-.18);
  }
  assert.equal(peaks.length,3);
  assert.ok(peaks[0]>peaks[1] && peaks[1]>peaks[2]);
  assert.deepEqual(pose(),rest);
});
