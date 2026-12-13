import assert from "node:assert/strict";
import test from "node:test";
import { Group, type Object3D } from "three";
import { figures, presets, type Figure } from "../src/tabletop/motion/figureCatalog.ts";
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
