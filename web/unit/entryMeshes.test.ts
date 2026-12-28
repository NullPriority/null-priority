import { recipes } from "../src/tabletop/scene/entry/recipes.ts";
import { impactField } from "../src/tabletop/scene/entry/impactField.ts";
import { angularSamples, radialSteps, surfaceWave } from "../src/tabletop/scene/entry/pressure.ts";
import test from "node:test";
import assert from "node:assert/strict";
import { buildEntry, freeEdges, manaSignature, motifs } from "../src/tabletop/scene/entry/aspects.ts";
import { canonicalEntryId, entryCases } from "../src/tabletop/dev/entryCases.ts";
import { colorEntries } from "../src/tabletop/dev/colorEntries.ts";

const signatures = Array.from({length:31},(_,i)=>[..."WUBRG"].filter((_,bit)=>(i+1)&(1<<bit)).join(""))
  .filter(k=>k.length>1);

test("all ten pairs, ten trios, five quartets and the five-color entry have distinct shapes and prints", () => {
  const actual = Object.keys(motifs).filter(k=>/^[WUBRG]{2,5}$/.test(k));
  assert.deepEqual(actual.sort(), signatures.slice().sort());
  assert.deepEqual(colorEntries.map(row=>row[0]).sort(), actual);
  assert.equal(new Set(colorEntries.map(row=>row[2])).size,26);
  assert.equal(new Set(signatures.map(k=>motifs[k])).size,26);
  for(const id of signatures){
    assert.ok(entryCases.some(c=>c.id==="entry/mix-"+id.toLowerCase()),id);
    assert.equal(manaSignature([...id,...id,"C"].reverse()),id);
  }
  assert.equal(canonicalEntryId("entry/two"),"entry/mix-bg");
  assert.equal(canonicalEntryId("entry/three"),"entry/mix-wub");
  assert.equal(canonicalEntryId("entry/five"),"entry/mix-wubrg");
  assert.equal(manaSignature(["C"]),"C");
});

test("local coordinates, birth times, colors and topology stay finite across camera orientations", () => {
  for (const key of Object.keys(motifs)) for (const aspect of [.72,1.4]) for (const seed of [.01,.37,.87]) {
    const a=buildEntry(key,seed,aspect)!;
    const b=buildEntry(key,seed,aspect)!;
    const positions=a.getAttribute("position");
    assert.ok(positions.count>0 && positions.count%3===0 && positions.count<=3000,key);
    for(const name of ["position","sprout","pigment","clock"]){
      const attr=a.getAttribute(name);
      assert.equal(attr.count,positions.count);
      assert.ok(attr.array.every(Number.isFinite),key+" "+name);
      assert.deepEqual(attr.array,b.getAttribute(name).array,key+" deterministic "+name);
    }
    const clock=a.getAttribute("clock");
    for(let i=0;i<clock.count;i++){
      assert.ok(clock.getX(i)+clock.getY(i)<.74,key+" arrives before fade");
      assert.ok(Math.abs(positions.getX(i))<1.3 && Math.abs(positions.getZ(i))<aspect/2+.86,key);
    }
    a.dispose(); b.dispose();
  }
});

test("only the edges shared with simultaneous neighbors compress",()=>{
  const center={x:100,y:0,width:94,height:134};
  const west={...center,x:0},east={...center,x:200};
  assert.deepEqual(freeEdges(center,[{row:center}]),[1,1]);
  const [left,right]=freeEdges(center,[{row:west},{row:east}]);
  assert.ok(left<.3 && right<.3 && left>0);
  assert.deepEqual(freeEdges(center,[{row:east}]),[1,right]);
  assert.deepEqual(freeEdges(center,[{row:{...west,y:200}}]),[1,1]);
});

test("every multicolor face produces a distinct continuous pressure surface rooted inside its contact edge", () => {
  assert.deepEqual(Object.keys(recipes).sort(),Object.keys(motifs).sort());
  const shapes = new Set<string>();
  for(const key of signatures) {
    const source=buildEntry(key,.32,1.4)!;
    const field=impactField(source,1.4,.2,1);
    assert.ok([...field.lobes,...field.tones].every(Number.isFinite));
    assert.ok(field.mirror===1 || field.mirror===-1);
    const surface=surfaceWave(source,key,1.4,.32);
    const pulse=surface.getAttribute("pulse"), position=surface.getAttribute("position");
    assert.equal(position.count,pulse.count);
    assert.equal(pulse.itemSize,4);
    assert.ok(pulse.array.every(Number.isFinite));
    assert.ok(surface.getIndex()!.count>4200);
    const stride=radialSteps+1;
    assert.equal(position.count,(angularSamples+1)*stride);
    for(let i=0;i<position.count;i+=stride){
      assert.ok(Math.abs(Math.max(Math.abs(position.getX(i)),Math.abs(position.getZ(i))/1.4)-.5)<.001);
      assert.equal(position.getY(i),0);
      assert.equal(position.getY(i+radialSteps),1);
    }
    const signal=Array.from({length:16},(_,i)=>pulse.getY(i*stride*(angularSamples/16)).toFixed(3)).join(",");
    shapes.add(signal);
    surface.dispose();
    source.dispose();
  }
  assert.equal(shapes.size,26);
});
