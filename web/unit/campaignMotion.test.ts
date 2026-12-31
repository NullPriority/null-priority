import assert from "node:assert/strict";
import test from "node:test";
import { dealPose, landing, openingMs, phases } from "../src/campaign/scene/packMotion.ts";
import { wrapperPanel, flexPanel } from "../src/campaign/scene/foil.ts";
import { pitch } from "../src/tabletop/scene/boardLayout/projection.ts";

test("the pack decelerates against the table and the strip separates before the foil is discarded", () => {
  assert.ok(landing(0).lift > .2);
  assert.equal(landing(.54).lift, 0);
  assert.ok(landing(.65).lift > 0);
  assert.ok(Math.abs(landing(1).lift) < 1e-10);
  assert.equal(landing(1).x, 0);
  for (const boss of [false,true]) {
    assert.equal(openingMs(boss,"still"), 0);
    assert.ok(openingMs(boss,"fast") <= 1200);
    assert.ok(openingMs(boss,"full") >= (boss ? 6000 : 3000));
    assert.ok(openingMs(boss,"full") <= (boss ? 8000 : 5000));
    let previous = 0;
    for (let i=0; i<=100; i++) {
      const cue = phases(i/100,boss);
      assert.ok(cue.time >= previous);
      assert.ok(cue.seal >= cue.peel && cue.tear >= cue.peel && cue.peel >= cue.discard);
      previous = cue.time;
    }
  }
});

test("seam vertices meet when sealed and pull apart in three dimensions without replacing the buffers", () => {
  const [left,right,strip] = ([-1,1,"strip"] as const).map(wrapperPanel);
  try {
    const seam = left.attributes.position;
    const other = right.attributes.position;
    const band = strip.attributes.position;
    const edge = left.parameters.widthSegments;
    assert.ok(Math.abs(seam.getX(edge) - other.getX(0)) < 1e-7);
    const cut = band.count - strip.parameters.widthSegments - 1;
    const sealY = band.getY(cut);
    const untouched = band.getY(strip.parameters.widthSegments);
    flexPanel(strip,"strip",.38,0);
    assert.ok(band.getY(cut) > sealY + .1);
    assert.equal(band.getY(strip.parameters.widthSegments), untouched);
    flexPanel(left,-1,1,.48);
    flexPanel(right,1,1,.48);
    assert.ok(other.getX(0)-seam.getX(edge) > .5);
    assert.ok(seam.getZ(edge) > .36);
    for (const mesh of [left,right,strip]) {
      assert.ok(mesh.attributes.position.array.every(Number.isFinite));
      assert.ok(mesh.attributes.normal.array.every(Number.isFinite));
    }
    flexPanel(left,-1,1,1);
    assert.equal(left.attributes.position, seam);
    assert.ok(seam.getX(edge) < -.75);
  } finally {
    left.dispose(); right.dispose(); strip.dispose();
  }
});

test("all five prints emerge in distinct order and finish face up, separated even on a narrow surface", () => {
  const poses = (t: number, compact: boolean) =>
    Array.from({ length: 5 }, (_,i) => dealPose(t,i,5,2,compact));
  for (const compact of [false,true]) {
    const half = poses(.618,compact);
    assert.ok(half[4].lift > half[0].lift);
    assert.equal(new Set(half.map(p => p.flip)).size,5);
    const last = poses(1,compact);
    for (const [i,p] of last.entries()) {
      assert.ok(Math.abs(p.flip)<1e-9);
      assert.ok(p.lift < 1e-9);
      assert.ok(p.scale === 1);
      for (const other of last.slice(i+1)) {
        assert.ok(Math.abs(p.x - other.x) >= 1 || Math.abs(p.y - other.y) >= 88 / 63);
      }
    }
  }
});

test("a print cannot pierce the still-sealed margins of the moving packet", () => {
  const panels = [wrapperPanel(-1),wrapperPanel(1)];
  try {
    for (let step=15; step<=32; step++) {
      const t=step/100;
      const pose = dealPose(t,4,5,4,false);
      const { tear, peel } = phases(t,false);
      const packetAngle = -pitch + peel*.16;
      assert.ok(Math.abs(pose.angle)<1e-8);
      assert.ok(Math.abs(pose.tilt-packetAngle)<1e-8);
      const top = (pose.lift+pose.stack)*Math.cos(packetAngle) + .88*.005;
      for (let side=0; side<2; side++) {
        const sheet = panels[side];
        flexPanel(sheet,side===0 ? -1 : 1,tear,peel);
        const pts = sheet.attributes.position;
        for (let i=0; i<pts.count; i++) {
          if (Math.abs(pts.getX(i))<.45 && Math.abs(pts.getY(i))<.63) assert.ok(pts.getZ(i)>top);
        }
      }
    }
  } finally {
    panels.forEach(panel => panel.dispose());
  }
});

test("a signature from any position occupies the center without hiding the other four", () => {
  for (const compact of [true,false]) for (let slot=0; slot<5; slot++) {
    const middle = Array.from({length:5},(_,i) => dealPose(.748,i,5,slot,compact));
    assert.ok(Math.abs(middle[slot].x)<.001 && middle[slot].scale>1.2);
    for (const [i, a] of middle.entries()) {
      for (const b of middle.slice(i+1)) {
        const gap = (a.scale+b.scale) / 2;
        assert.ok(Math.abs(a.x-b.x) >= gap || Math.abs(a.y-b.y) >= gap * 88/63);
      }
    }
    assert.ok(middle[slot].lift>Math.max(...middle.filter((_,i)=>i!==slot).map(p=>p.lift)));
  }
});
